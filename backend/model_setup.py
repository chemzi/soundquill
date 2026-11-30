"""Find reusable local speech models; download missing ones only with explicit consent.

Design rules (keep in sync with INTEGRATION_NOTES.md):
- Detection is read-only and never touches the network.
- Detected models are reused in place; they are never copied, moved or deleted.
- A download needs ``consent=True`` from a user action, a fully pinned manifest
  (fixed source revision + size + SHA-256 for every file), HTTPS on every hop,
  and enough free disk space. Partial files resume with HTTP Range.
- Files are verified before they become visible; the final folder appears
  atomically. An existing folder that fails verification is renamed, never removed.
- runtime.json is merged, never silently replaced: only missing or broken
  model keys are filled, and an unreadable file is left untouched.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit

SCHEMA = 1
UNPINNED = 'UNPINNED'
CHUNK = 1 << 20
RECEIPT = '.soundquill-model.json'
SHA256 = re.compile(r'^[0-9a-f]{64}$')
USER_AGENT = 'SoundQuill-ModelSetup/1'
CONFIG_WRITE_LOCK = threading.Lock()


class ModelSetupError(RuntimeError):
    def __init__(self, message, code='model_setup', resumable=False):
        super().__init__(message)
        self.code = code
        self.resumable = resumable


class Cancelled(ModelSetupError):
    def __init__(self):
        super().__init__('下载已取消，已下载部分会保留以便续传。', 'cancelled', True)


# --------------------------------------------------------------------------- manifest

def load_manifest(path):
    try:
        manifest = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ModelSetupError('模型清单无法读取。', 'manifest_unreadable') from None
    if not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA or not isinstance(manifest.get('models'), list):
        raise ModelSetupError('模型清单版本不受支持。', 'manifest_schema')
    seen = set()
    for model in manifest['models']:
        if not isinstance(model, dict) or model.get('id') in seen or model.get('engine') not in ('sensevoice', 'nano'):
            raise ModelSetupError('模型清单条目无效。', 'manifest_entry')
        seen.add(model['id'])
        for component in _components(model):
            for item in component['files']:
                _safe_relative(item.get('path'))
    return manifest


def find_model(manifest, model_id):
    for model in manifest['models']:
        if model['id'] == model_id:
            return model
    raise ModelSetupError('未知模型。', 'unknown_model')


def _components(model):
    yield model
    if isinstance(model.get('code'), dict):
        yield model['code']


def component_pinned(component):
    files = component.get('files') or []
    sources = component.get('sources') or {}
    overrides = [override for source in sources.values() for override in source.get('overrides', {}).values()]
    return bool(files) and (bool(sources) or component.get('bundled') is True) and all(
        isinstance(item.get('size'), int) and item['size'] >= 0 and isinstance(item.get('sha256'), str) and SHA256.match(item['sha256'])
        for item in files) and all(
        isinstance(source.get('revision'), str) and source['revision'] and source['revision'] != UNPINNED
        for source in [*sources.values(), *overrides])


def model_pinned(model):
    return all(component_pinned(component) for component in _components(model))


def download_bytes(model):
    return sum(item['size'] for component in _components(model) if not component.get('bundled')
               for item in component['files'] if isinstance(item.get('size'), int))


def _safe_relative(value):
    if not isinstance(value, str) or not value or '\\' in value or len(value) > 512:
        raise ModelSetupError('模型清单包含无效路径。', 'manifest_path')
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ('', '.', '..') or ':' in part for part in path.parts):
        raise ModelSetupError('模型清单包含无效路径。', 'manifest_path')
    return path


def _safe_join(root, relative):
    target = Path(root).joinpath(*_safe_relative(relative).parts)
    resolved_root = Path(root).resolve()
    if resolved_root != target.resolve() and resolved_root not in target.resolve().parents:
        raise ModelSetupError('模型文件路径越界。', 'manifest_path')
    return target


# --------------------------------------------------------------------------- detection

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for block in iter(lambda: source.read(CHUNK), b''):
            digest.update(block)
    return digest.hexdigest()


def check_model_dir(path, model, deep=False):
    """Cheap structural check by default; ``deep`` also verifies pinned hashes."""
    try:
        root = Path(path)
        if not root.is_absolute() or not root.is_dir():
            return False, '目录不存在'
        for name in model.get('required_files') or []:
            # Hugging Face snapshots link the files to their local blobs directory.
            item = root.joinpath(*_safe_relative(name).parts)
            if not item.is_file() or item.stat().st_size == 0:
                return False, f'缺少 {name}'
        if deep:
            if not component_pinned(model):
                return False, '模型清单尚未固定校验值'
            for entry in model['files']:
                item = _safe_join(root, entry['path'])
                if not item.is_file() or item.stat().st_size != entry['size'] or file_sha256(item) != entry['sha256']:
                    return False, f'{entry["path"]} 校验不一致'
        return True, ''
    except (OSError, ModelSetupError) as error:
        return False, str(error) or '无法读取'


def check_code_dir(path, code):
    """The Nano worker refuses code whose reviewed files changed; mirror that here."""
    try:
        root = Path(path)
        if not root.is_absolute() or not root.is_dir():
            return False, '目录不存在'
        for name, expected in (code.get('verify_only') or {}).items():
            item = _safe_join(root, name)
            if not item.is_file() or file_sha256(item) != expected:
                return False, f'{name} 与已审阅版本不一致'
        return True, ''
    except (OSError, ModelSetupError) as error:
        return False, str(error) or '无法读取'


def _read_config(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _cache_roots(kind, env, home):
    if kind == 'modelscope':
        roots = [env.get('MODELSCOPE_CACHE'), str(home / '.cache' / 'modelscope' / 'hub')]
    else:
        roots = [env.get('HF_HUB_CACHE'), env.get('HUGGINGFACE_HUB_CACHE'),
                 str(Path(env['HF_HOME']) / 'hub') if env.get('HF_HOME') else None,
                 str(home / '.cache' / 'huggingface' / 'hub')]
    seen = []
    for root in roots:
        if root and Path(root).is_absolute() and Path(root) not in seen:
            seen.append(Path(root))
    return seen


def cache_candidates(model, env=None, home=None):
    """Known on-disk layouts of the ModelScope and Hugging Face caches. No scanning beyond them."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    detect = model.get('detect') or {}
    for root in _cache_roots('modelscope', env, home):
        for repo in detect.get('modelscope', []):
            yield root / 'models' / repo, 'modelscope-cache'
            yield root / repo, 'modelscope-cache'
    for root in _cache_roots('huggingface', env, home):
        for repo in detect.get('huggingface', []):
            snapshots = root / ('models--' + repo.replace('/', '--')) / 'snapshots'
            try:
                found = sorted((p for p in snapshots.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
            except OSError:
                found = []
            for snapshot in found:
                yield snapshot, 'huggingface-cache'


def detect_models(manifest, *, runtime_path, models_root, config_hints=(), env=None, home=None, bundled_code=None):
    """Return what is usable right now, in priority order. Read-only and offline.

    ``config_hints`` are (path, origin) pairs of other runtime.json-style files,
    e.g. a previous install or the developer's .local-runtime.json.
    """
    current = _read_config(runtime_path) if Path(runtime_path).exists() else {}
    configs = [(current or {}, 'configured')] + [(_read_config(p) or {}, origin) for p, origin in config_hints if Path(p).is_file()]
    result = {'manifest_revision': manifest.get('manifest_revision'), 'runtime_config_readable': current is not None,
              'models_root': str(models_root), 'asr_python': None, 'models': []}
    for config, origin in configs:
        candidate = config.get('asr_python')
        if isinstance(candidate, str) and Path(candidate).is_absolute() and Path(candidate).is_file():
            result['asr_python'] = {'path': candidate, 'origin': origin}
            break
    for model in manifest['models']:
        key = model['config_key']
        candidates = [(config.get(key), origin, config.get(model.get('revision_key'))) for config, origin in configs[:1]]
        candidates.append((str(Path(models_root) / model['id']), 'managed', None))
        candidates += [(config.get(key), origin, config.get(model.get('revision_key'))) for config, origin in configs[1:]]
        candidates += [(str(path), origin, None) for path, origin in cache_candidates(model, env, home)]
        entry = {'id': model['id'], 'engine': model['engine'], 'default': bool(model.get('default')),
                 'display': model.get('display'), 'found': False, 'path': None, 'origin': None, 'revision': None,
                 'configured': False, 'rejected': [],
                 'download': {'available': model_pinned(model), 'bytes': download_bytes(model),
                              'sources': {name: source.get('label') for name, source in model['sources'].items()},
                              'license_url': model.get('license_url')}}
        for path, origin, revision in candidates:
            if not isinstance(path, str) or not path:
                continue
            ok, reason = check_model_dir(path, model)
            if not ok:
                if origin == 'configured':
                    entry['rejected'].append({'origin': origin, 'reason': reason})
                continue
            entry.update(found=True, path=str(Path(path)), origin=origin, configured=origin == 'configured',
                         revision=revision or _receipt_revision(path) or 'local-cache-revision-unverified')
            break
        code = model.get('code')
        if code:
            entry['code'] = _detect_code(code, configs, models_root, bundled_code)
            entry['found'] = entry['found'] and entry['code']['found']
            entry['configured'] = entry['configured'] and entry['code']['configured']
        result['models'].append(entry)
    return result


def _detect_code(code, configs, models_root, bundled_code):
    key = code['config_key']
    candidates = [(config.get(key), origin) for config, origin in configs[:1]]
    candidates.append((str(Path(models_root) / code['id']), 'managed'))
    candidates += [(config.get(key), origin) for config, origin in configs[1:]]
    if code.get('bundled') and bundled_code:
        candidates.append((str(bundled_code / code['id']), 'bundled-code'))
    for path, origin in candidates:
        if isinstance(path, str) and path and check_code_dir(path, code)[0]:
            return {'found': True, 'path': str(Path(path)), 'origin': origin, 'configured': origin == 'configured'}
    return {'found': False, 'path': None, 'origin': None, 'configured': False}


def _receipt_revision(path):
    receipt = _read_config(Path(path) / RECEIPT)
    return receipt.get('revision') if receipt else None


# --------------------------------------------------------------------------- runtime.json merge

def merge_runtime_config(path, updates, manifest=None):
    """Fill only missing or broken keys; keep everything else byte-for-byte meaningful."""
    with CONFIG_WRITE_LOCK:
        return _merge_runtime_config(path, updates, manifest)


def _merge_runtime_config(path, updates, manifest):
    path = Path(path)
    if path.exists():
        current = _read_config(path)
        if current is None:
            raise ModelSetupError('已有本地转写配置无法读取，原文件已保留；请先修复后再使用检测到的模型。', 'runtime_config_unreadable')
    else:
        current = {}
    invalid = set()
    for model in (manifest or {}).get('models', []):
        key = model['config_key']
        if key in updates and current.get(key) and not check_model_dir(current[key], model)[0]:
            invalid.add(key)
        code = model.get('code')
        if code and code['config_key'] in updates:
            key = code['config_key']
            if current.get(key) and not check_code_dir(current[key], code)[0]:
                invalid.add(key)
    changed = {}
    for key, value in updates.items():
        existing = current.get(key)
        broken = not isinstance(existing, str) or not existing or (key.endswith(('_model', '_code', '_python')) and not Path(existing).exists())
        if key.endswith('_revision'):
            broken = key[:-len('_revision')] + '_model' in changed or not existing
        if (broken or key in invalid) and existing != value:
            current[key] = changed[key] = value
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
        temp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temp, path)
    return changed


def adopt_detected(detection, runtime_path, manifest, model_ids=None):
    """Point runtime.json at models that were found locally. No copy, no download."""
    updates = {}
    for entry in detection['models']:
        if not entry['found'] or (model_ids is not None and entry['id'] not in model_ids):
            continue
        model = find_model(manifest, entry['id'])
        updates[model['config_key']] = entry['path']
        if model.get('revision_key'):
            updates[model['revision_key']] = entry['revision']
        if model.get('code') and entry.get('code', {}).get('found'):
            updates[model['code']['config_key']] = entry['code']['path']
    if detection.get('asr_python'):
        updates['asr_python'] = detection['asr_python']['path']
    return merge_runtime_config(runtime_path, updates, manifest)


# --------------------------------------------------------------------------- download

class HttpxFetcher:
    """Production HTTP layer. Every hop, including redirects, must be HTTPS."""

    def __init__(self, timeout=60.0):
        import httpx  # bundled with the backend already; imported lazily for tests

        def https_only(request):
            if request.url.scheme != 'https':
                raise ModelSetupError('下载地址被重定向到非 HTTPS 地址，已停止。', 'insecure_redirect')

        self._client = httpx.Client(follow_redirects=True, headers={'User-Agent': USER_AGENT},
                                    timeout=httpx.Timeout(timeout, connect=15.0), event_hooks={'request': [https_only]})
        self._errors = (httpx.HTTPError,)

    def stream(self, url, headers):
        return _HttpxStream(self._client, url, headers, self._errors)

    def close(self):
        self._client.close()


class _HttpxStream:
    def __init__(self, client, url, headers, errors):
        self._context = client.stream('GET', url, headers=headers)
        self._errors = errors

    def __enter__(self):
        try:
            response = self._context.__enter__()
        except self._errors as error:
            raise ModelSetupError(f'网络连接失败：{type(error).__name__}', 'network', True) from None
        self.status = response.status_code
        self.headers = {key.lower(): value for key, value in response.headers.items()}
        self.final_url = str(response.url)
        self._response = response
        return self

    def iter_bytes(self):
        try:
            yield from self._response.iter_bytes(CHUNK)
        except self._errors as error:
            raise ModelSetupError(f'下载中断：{type(error).__name__}', 'network', True) from None

    def __exit__(self, *exc):
        return self._context.__exit__(*exc)


def _source_url(source, relative):
    source = source.get('overrides', {}).get(relative, source)
    relative = source.get('path', relative)
    template, revision = source['url'], source['revision']
    url = template.replace('{revision}', quote(revision, safe='')).replace('{path}', quote(relative, safe='/'))
    if urlsplit(url).scheme != 'https':
        raise ModelSetupError('模型来源必须使用 HTTPS。', 'insecure_source')
    return url


def _fetch_file(fetcher, url, part, size, expected_sha, on_bytes, cancel):
    if cancel.is_set():
        raise Cancelled()
    if size == 0 and not part.exists():
        part.touch()
    digest = hashlib.sha256()
    offset = part.stat().st_size if part.exists() else 0
    if offset > size:
        part.unlink()
        offset = 0
    if offset:
        with open(part, 'rb') as existing:
            for block in iter(lambda: existing.read(CHUNK), b''):
                digest.update(block)
        on_bytes(offset)
    if offset < size:
        headers = {'Range': f'bytes={offset}-'} if offset else {}
        with fetcher.stream(url, headers) as response:
            if urlsplit(response.final_url).scheme != 'https':
                raise ModelSetupError('下载地址被重定向到非 HTTPS 地址，已停止。', 'insecure_redirect')
            if offset and response.status == 200:
                on_bytes(-offset)
                offset, digest = 0, hashlib.sha256()
            elif offset and response.status == 206:
                if not response.headers.get('content-range', '').startswith(f'bytes {offset}-'):
                    raise ModelSetupError('服务器续传范围不一致。', 'bad_range', True)
            elif response.status != 200:
                raise ModelSetupError(f'下载失败（HTTP {response.status}）。', 'http_error', response.status >= 500 or response.status == 429)
            with open(part, 'ab' if offset else 'wb') as output:
                for block in response.iter_bytes():
                    if cancel.is_set():
                        raise Cancelled()
                    offset += len(block)
                    if offset > size:
                        raise ModelSetupError('下载内容大于清单记录，已停止。', 'size_mismatch')
                    output.write(block)
                    digest.update(block)
                    on_bytes(len(block))
                output.flush()
                os.fsync(output.fileno())
    if offset != size:
        raise ModelSetupError('下载未完成，可稍后续传。', 'incomplete', True)
    if digest.hexdigest() != expected_sha:
        part.unlink(missing_ok=True)
        raise ModelSetupError('文件校验失败（SHA-256 不一致），已删除该文件的下载部分。', 'integrity')


def download_component(component, source_name, models_root, *, consent, fetcher, cancel, progress=lambda event: None,
                       free_bytes=lambda path: shutil.disk_usage(path).free):
    if consent is not True:
        raise ModelSetupError('需要用户明确同意后才能下载模型。', 'consent_required')
    if not component_pinned(component):
        raise ModelSetupError('此模型的下载清单尚未固定版本和校验值，暂不提供下载。', 'manifest_unpinned')
    source = (component.get('sources') or {}).get(source_name)
    if not source:
        raise ModelSetupError('未知下载来源。', 'unknown_source')
    root = Path(models_root)
    if not root.is_absolute():
        raise ModelSetupError('模型目录必须是绝对路径。', 'models_root')
    root.mkdir(parents=True, exist_ok=True)
    final = root / component['id']
    if final.is_dir() and _verified(final, component):
        return {'path': str(final), 'reused': True}
    staging = root / ('.' + component['id'] + '.partial')
    staging.mkdir(exist_ok=True)
    total = sum(item['size'] for item in component['files'])
    have = sum(min(_size(_safe_join(staging, item['path']) if _done(staging, item) else _part(staging, item)), item['size'])
               for item in component['files'])
    if free_bytes(root) < (total - have) * 1.05 + (64 << 20):
        raise ModelSetupError('磁盘空间不足，请清理后重试或更换模型目录。', 'disk_space')
    state = {'done': 0}

    def on_bytes(count):
        state['done'] += count
        progress({'component': component['id'], 'bytes_done': state['done'], 'bytes_total': total})

    for item in component['files']:
        target = _safe_join(staging, item['path'])
        if _done(staging, item):
            on_bytes(item['size'])
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        progress({'component': component['id'], 'file': item['path'], 'bytes_done': state['done'], 'bytes_total': total})
        part = _part(staging, item)
        _fetch_file(fetcher, _source_url(source, item['path']), part, item['size'], item['sha256'], on_bytes, cancel)
        os.replace(part, target)
        _mark_done(staging, item)
    progress({'component': component['id'], 'stage': 'verifying', 'bytes_done': total, 'bytes_total': total})
    for item in component['files']:
        target = _safe_join(staging, item['path'])
        if target.stat().st_size != item['size'] or file_sha256(target) != item['sha256']:
            target.unlink()
            raise ModelSetupError('最终校验失败，未启用该模型。', 'integrity')
    receipt = {'id': component['id'], 'source': source_name, 'revision': f'{source_name}@{source["revision"]}',
               'verified_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
               'files': {item['path']: item['sha256'] for item in component['files']}}
    (staging / RECEIPT).write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    if final.exists():
        final.rename(root / (component['id'] + '.invalid-' + uuid.uuid4().hex[:8]))
    for attempt in range(3):
        try:
            os.replace(staging, final)
            break
        except PermissionError as error:
            if getattr(error, 'winerror', None) not in (5, 32) or attempt == 2:
                raise
            time.sleep(.15)
    for marker in final.glob('.done-*'):
        marker.unlink(missing_ok=True)
    return {'path': str(final), 'reused': False, 'revision': receipt['revision']}


def _size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _part(staging, item):
    target = _safe_join(staging, item['path'])
    return target.with_name(target.name + '.part')


def _marker(staging, item):
    return staging / ('.done-' + item['sha256'])


def _done(staging, item):
    target = _safe_join(staging, item['path'])
    return _marker(staging, item).is_file() and target.is_file() and target.stat().st_size == item['size']


def _mark_done(staging, item):
    _marker(staging, item).write_text(item['path'], encoding='utf-8')


def _verified(folder, component):
    receipt = _read_config(folder / RECEIPT)
    if not receipt or receipt.get('files') != {item['path']: item['sha256'] for item in component['files']}:
        return False
    return all(_safe_join(folder, item['path']).is_file() and _safe_join(folder, item['path']).stat().st_size == item['size']
               for item in component['files'])


def download_model(model, source_name, models_root, *, consent, fetcher, cancel, progress=lambda event: None,
                   bundled_code=None, **kwargs):
    """Download a model (and, for Nano, its reviewed model code). Returns runtime.json updates."""
    result = download_component(model, source_name, models_root, consent=consent, fetcher=fetcher, cancel=cancel,
                                progress=progress, **kwargs)
    updates = {model['config_key']: result['path']}
    if model.get('revision_key'):
        updates[model['revision_key']] = result.get('revision') or _receipt_revision(result['path']) or 'local-cache-revision-unverified'
    code = model.get('code')
    if code:
        if code.get('bundled'):
            code_path = str(bundled_code / code['id']) if bundled_code else None
        else:
            code_source = next(iter(code['sources']))
            code_path = download_component(code, code_source, models_root, consent=consent, fetcher=fetcher,
                                           cancel=cancel, progress=progress, **kwargs)['path']
        if not code_path or not check_code_dir(code_path, code)[0]:
            raise ModelSetupError('Nano 模型代码与已审阅版本不一致，未启用。', 'integrity')
        updates[code['config_key']] = code_path
    return updates


# --------------------------------------------------------------------------- job manager + API

class DownloadManager:
    """One download at a time, in a background thread, with a pollable snapshot."""

    def __init__(self, manifest, runtime_path, models_root, fetcher_factory=HttpxFetcher, bundled_code=None):
        self.manifest, self.runtime_path, self.models_root = manifest, Path(runtime_path), Path(models_root)
        self.fetcher_factory = fetcher_factory
        self.bundled_code = bundled_code
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None
        self._state = {'state': 'idle'}

    def snapshot(self):
        with self._lock:
            return dict(self._state)

    def start(self, model_id, source, consent):
        model = find_model(self.manifest, model_id)
        if consent is not True:
            raise ModelSetupError('需要用户明确同意后才能下载模型。', 'consent_required')
        if source not in model['sources']:
            raise ModelSetupError('未知下载来源。', 'unknown_source')
        if not model_pinned(model):
            raise ModelSetupError('此模型的下载清单尚未固定版本和校验值，暂不提供下载。', 'manifest_unpinned')
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise ModelSetupError('已有模型下载正在进行。', 'busy')
            self._cancel = threading.Event()
            self._state = {'state': 'running', 'id': uuid.uuid4().hex, 'model': model_id, 'source': source,
                           'bytes_done': 0, 'bytes_total': download_bytes(model), 'file': None, 'error': None}
            self._thread = threading.Thread(target=self._run, args=(model, source, self._cancel), daemon=True)
            self._thread.start()
            return dict(self._state)

    def cancel(self):
        self._cancel.set()
        return self.snapshot()

    def _update(self, **values):
        with self._lock:
            self._state.update(values)

    def _run(self, model, source, cancel):
        fetcher = None
        offset = {'base': 0, 'component': model['id']}

        def progress(event):
            if event.get('component') != offset['component']:
                offset['base'] = self.snapshot().get('bytes_done', 0)
                offset['component'] = event.get('component')
            self._update(bytes_done=offset['base'] + event.get('bytes_done', 0),
                         **({'file': event['file']} if 'file' in event else {}),
                         **({'stage': event['stage']} if 'stage' in event else {}))
        try:
            fetcher = self.fetcher_factory()
            updates = download_model(model, source, self.models_root, consent=True, fetcher=fetcher, cancel=cancel,
                                     progress=progress, bundled_code=self.bundled_code)
            changed = merge_runtime_config(self.runtime_path, updates, self.manifest)
            self._update(state='done', file=None, configured=sorted(changed))
        except ModelSetupError as error:
            self._update(state='cancelled' if error.code == 'cancelled' else 'failed', error=str(error), code=error.code,
                         resumable=error.resumable)
        except Exception as error:  # keep the API alive; detail stays local
            self._update(state='failed', error='模型下载失败：' + type(error).__name__, code='unexpected', resumable=True)
        finally:
            close = getattr(fetcher, 'close', None)
            if close:
                close()


def install_model_routes(app, *, manifest_path, runtime_path, models_root, config_hints=()):
    """Register /api/models endpoints. They sit behind the app's existing session-capability middleware."""
    from fastapi import HTTPException

    manifest = load_manifest(manifest_path)
    bundled_code = Path(manifest_path).parent / 'model-code'
    manager = DownloadManager(manifest, runtime_path(), models_root, bundled_code=bundled_code)

    def fail(error):
        status = {'consent_required': 400, 'unknown_source': 400, 'unknown_model': 404, 'busy': 409,
                  'manifest_unpinned': 409, 'runtime_config_unreadable': 409}.get(error.code, 500)
        raise HTTPException(status, str(error)) from None

    def detection():
        return detect_models(manifest, runtime_path=runtime_path(), models_root=models_root,
                             config_hints=config_hints, bundled_code=bundled_code)

    @app.get('/api/models')
    def models_status():
        return {**detection(), 'download_job': manager.snapshot()}

    @app.post('/api/models/adopt')
    def models_adopt(payload: dict):
        ids = payload.get('models')
        if ids is not None and (not isinstance(ids, list) or not all(isinstance(item, str) for item in ids)):
            raise HTTPException(400, '模型列表无效。')
        try:
            changed = adopt_detected(detection(), runtime_path(), manifest, ids)
        except ModelSetupError as error:
            fail(error)
        return {'configured': sorted(changed), **detection()}

    @app.post('/api/models/download')
    def models_download(payload: dict):
        try:
            return manager.start(payload.get('model'), payload.get('source'), payload.get('consent'))
        except ModelSetupError as error:
            fail(error)

    @app.get('/api/models/download')
    def models_download_status():
        return manager.snapshot()

    @app.post('/api/models/download/cancel')
    def models_download_cancel():
        return manager.cancel()

    return manager
