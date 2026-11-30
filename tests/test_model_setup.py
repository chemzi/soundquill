"""Offline tests for backend/model_setup.py: no network, no real models.

Runs under pytest, or standalone: ``python tests/test_model_setup.py``.
"""
import hashlib
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import model_setup as ms  # noqa: E402

PAYLOAD = {'model.pt': b'M' * 300_000, 'config.yaml': b'cfg: 1\n', 'am.mvn': b'mvn', 'bpe.model': b'bpe'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(pinned=True, payload=PAYLOAD):
    files = [{'path': name, 'size': len(data) if pinned else None, 'sha256': sha(data) if pinned else 'UNPINNED'}
             for name, data in payload.items()]
    return {'schema': 1, 'manifest_revision': 't', 'models': [{
        'id': 'sensevoice-small', 'engine': 'sensevoice', 'default': True, 'config_key': 'sensevoice_model',
        'revision_key': 'sensevoice_revision', 'required_files': ['model.pt', 'config.yaml'],
        'detect': {'modelscope': ['iic/SenseVoiceSmall'], 'huggingface': ['FunAudioLLM/SenseVoiceSmall']},
        'sources': {'mirror': {'label': 'm', 'url': 'https://models.example/{revision}/{path}', 'revision': 'abc' if pinned else 'UNPINNED'}},
        'files': files}]}


class FakeStream:
    def __init__(self, fetcher, url, headers):
        self.fetcher, self.url, self.headers_in = fetcher, url, headers

    def __enter__(self):
        data = self.fetcher.files[self.url.rsplit('/', 1)[-1]]
        self.fetcher.requests.append((self.url, dict(self.headers_in)))
        start = 0
        rng = self.headers_in.get('Range')
        if rng and not self.fetcher.ignore_range:
            start = int(rng.split('=')[1].rstrip('-'))
            self.status, self.headers = 206, {'content-range': f'bytes {start}-{len(data) - 1}/{len(data)}'}
        else:
            self.status, self.headers = 200, {}
        self.final_url = self.fetcher.final_url or self.url
        self.body = data[start:]
        return self

    def iter_bytes(self):
        sent = 0
        for index in range(0, len(self.body), 65536):
            block = self.body[index:index + 65536]
            if self.fetcher.fail_after is not None and sent + len(block) > self.fetcher.fail_after:
                self.fetcher.fail_after = None
                raise ms.ModelSetupError('simulated drop', 'network', True)
            sent += len(block)
            yield block

    def __exit__(self, *exc):
        return False


class FakeFetcher:
    def __init__(self, files, fail_after=None, ignore_range=False, final_url=None):
        self.files, self.fail_after, self.ignore_range, self.final_url = files, fail_after, ignore_range, final_url
        self.requests = []

    def stream(self, url, headers):
        return FakeStream(self, url, headers)


def run(model, root, fetcher, consent=True, cancel=None, **kw):
    return ms.download_model(model, 'mirror', root, consent=consent, fetcher=fetcher, cancel=cancel or threading.Event(), **kw)


def test_consent_and_pinning_are_required(tmp):
    model = manifest()['models'][0]
    for consent in (False, None, 'yes'):
        try:
            run(model, tmp, FakeFetcher(PAYLOAD), consent=consent)
            raise AssertionError('download without consent')
        except ms.ModelSetupError as error:
            assert error.code == 'consent_required'
    try:
        run(manifest(pinned=False)['models'][0], tmp, FakeFetcher(PAYLOAD))
        raise AssertionError('unpinned download')
    except ms.ModelSetupError as error:
        assert error.code == 'manifest_unpinned'
    assert not (tmp / 'sensevoice-small').exists()


def test_download_verifies_and_appears_atomically(tmp):
    model = manifest()['models'][0]
    updates = run(model, tmp, FakeFetcher(PAYLOAD))
    final = tmp / 'sensevoice-small'
    assert updates['sensevoice_model'] == str(final) and updates['sensevoice_revision'] == 'mirror@abc'
    assert all((final / name).read_bytes() == data for name, data in PAYLOAD.items())
    assert not list(tmp.glob('.*.partial')) and not list(final.rglob('*.part'))
    again = FakeFetcher(PAYLOAD)
    run(model, tmp, again)
    assert again.requests == [], 'verified model must be reused, not re-downloaded'


def test_interrupted_download_resumes_with_range(tmp):
    model = manifest()['models'][0]
    flaky = FakeFetcher(PAYLOAD, fail_after=200_000)
    try:
        run(model, tmp, flaky)
        raise AssertionError('expected interruption')
    except ms.ModelSetupError as error:
        assert error.resumable
    part = tmp / '.sensevoice-small.partial' / 'model.pt.part'
    assert 0 < part.stat().st_size < len(PAYLOAD['model.pt'])
    resumed = FakeFetcher(PAYLOAD)
    run(model, tmp, resumed)
    model_requests = [h for url, h in resumed.requests if url.endswith('model.pt')]
    assert model_requests and model_requests[0].get('Range', '').startswith('bytes=')
    assert (tmp / 'sensevoice-small' / 'model.pt').read_bytes() == PAYLOAD['model.pt']


def test_server_ignoring_range_restarts_cleanly(tmp):
    model = manifest()['models'][0]
    try:
        run(model, tmp, FakeFetcher(PAYLOAD, fail_after=100_000))
    except ms.ModelSetupError:
        pass
    run(model, tmp, FakeFetcher(PAYLOAD, ignore_range=True))
    assert (tmp / 'sensevoice-small' / 'model.pt').read_bytes() == PAYLOAD['model.pt']


def test_tampered_bytes_are_rejected(tmp):
    model = manifest()['models'][0]
    evil = dict(PAYLOAD, **{'config.yaml': b'cfg: 2\n'})
    try:
        run(model, tmp, FakeFetcher(evil))
        raise AssertionError('tampered file accepted')
    except ms.ModelSetupError as error:
        assert error.code == 'integrity'
    assert not (tmp / 'sensevoice-small').exists()


def test_insecure_redirect_and_disk_space(tmp):
    model = manifest()['models'][0]
    try:
        run(model, tmp, FakeFetcher(PAYLOAD, final_url='http://models.example/x'))
        raise AssertionError('http redirect accepted')
    except ms.ModelSetupError as error:
        assert error.code == 'insecure_redirect'
    try:
        run(model, tmp / 'b', FakeFetcher(PAYLOAD), free_bytes=lambda path: 10)
        raise AssertionError('disk check skipped')
    except ms.ModelSetupError as error:
        assert error.code == 'disk_space'


def test_path_traversal_in_manifest_is_refused(tmp):
    for bad in ('../evil.pt', '/abs.pt', 'a/../../b', 'C:/x', 'a\\b'):
        try:
            ms._safe_relative(bad)
            raise AssertionError(bad)
        except ms.ModelSetupError:
            pass


def make_model(folder):
    folder.mkdir(parents=True)
    for name, data in PAYLOAD.items():
        (folder / name).write_bytes(data)
    return folder


def test_detection_prefers_configured_then_managed_then_caches(tmp):
    m = manifest()
    home, root = tmp / 'home', tmp / 'models'
    hf = make_model(home / '.cache/huggingface/hub/models--FunAudioLLM--SenseVoiceSmall/snapshots/rev1')
    runtime = tmp / 'runtime.json'
    found = ms.detect_models(m, runtime_path=runtime, models_root=root, env={}, home=home)['models'][0]
    assert found['found'] and found['origin'] == 'huggingface-cache' and found['path'] == str(hf)
    ms_cache = make_model(home / '.cache/modelscope/hub/models/iic/SenseVoiceSmall')
    found = ms.detect_models(m, runtime_path=runtime, models_root=root, env={}, home=home)['models'][0]
    assert found['origin'] == 'modelscope-cache' and found['path'] == str(ms_cache)
    managed = make_model(root / 'sensevoice-small')
    assert ms.detect_models(m, runtime_path=runtime, models_root=root, env={}, home=home)['models'][0]['origin'] == 'managed'
    mine = make_model(tmp / 'my-model')
    runtime.write_text(json.dumps({'sensevoice_model': str(mine)}))
    found = ms.detect_models(m, runtime_path=runtime, models_root=root, env={}, home=home)['models'][0]
    assert found['origin'] == 'configured' and found['path'] == str(mine)
    (mine / 'model.pt').unlink()
    found = ms.detect_models(m, runtime_path=runtime, models_root=root, env={}, home=home)['models'][0]
    assert found['origin'] == 'managed' and found['path'] == str(managed) and found['rejected']


def test_legacy_install_hint_is_reused(tmp):
    m = manifest()
    old = make_model(tmp / 'old-install-model')
    hint = tmp / 'SoundQuill-old' / 'runtime.json'
    hint.parent.mkdir()
    hint.write_text(json.dumps({'sensevoice_model': str(old), 'sensevoice_revision': 'r-old', 'asr_python': sys.executable}))
    result = ms.detect_models(m, runtime_path=tmp / 'runtime.json', models_root=tmp / 'models', config_hints=[(hint, 'previous-install')], env={}, home=tmp / 'h')
    entry = result['models'][0]
    assert entry['origin'] == 'previous-install' and entry['revision'] == 'r-old' and result['asr_python']['path'] == sys.executable


def test_adopt_merges_without_clobbering(tmp):
    m = manifest()
    model = make_model(tmp / 'cache-model')
    runtime = tmp / 'runtime.json'
    runtime.write_text(json.dumps({'api_python': 'keep-me', 'nano_model': '/elsewhere'}))
    detection = ms.detect_models(m, runtime_path=runtime, models_root=tmp / 'models', config_hints=[], env={'MODELSCOPE_CACHE': str(tmp / 'none')}, home=tmp / 'h')
    detection['models'][0].update(found=True, path=str(model), revision='local-cache-revision-unverified')
    changed = ms.adopt_detected(detection, runtime, m)
    saved = json.loads(runtime.read_text())
    assert changed == {'sensevoice_model': str(model), 'sensevoice_revision': 'local-cache-revision-unverified'}
    assert saved['api_python'] == 'keep-me' and saved['nano_model'] == '/elsewhere'
    other = make_model(tmp / 'other')
    assert ms.merge_runtime_config(runtime, {'sensevoice_model': str(other)}) == {}, 'valid configured path must win'
    runtime.write_text('{broken')
    try:
        ms.merge_runtime_config(runtime, {'sensevoice_model': str(model)})
        raise AssertionError('unreadable config overwritten')
    except ms.ModelSetupError as error:
        assert error.code == 'runtime_config_unreadable'
    assert runtime.read_text() == '{broken'


def test_shipped_manifest_is_pinned_and_bundled_code_matches_worker(tmp):
    from backend.asr_worker import REVIEWED_ALIGNMENT
    from backend.initialization import SENSEVOICE_REQUIRED_FILES

    shipped = ms.load_manifest(ROOT / 'packaging' / 'models.manifest.json')
    assert shipped['default_model'] == 'sensevoice-small'
    nano = ms.find_model(shipped, 'fun-asr-nano')
    assert all(ms.model_pinned(model) for model in shipped['models'])
    assert tuple(ms.find_model(shipped, 'sensevoice-small')['required_files']) == SENSEVOICE_REQUIRED_FILES
    assert nano['code']['verify_only'] == REVIEWED_ALIGNMENT
    code = ROOT / 'packaging/model-code' / nano['code']['id']
    assert ms.check_code_dir(code, nano['code']) == (True, '')
    for entry in nano['code']['files']:
        assert (code / entry['path']).stat().st_size == entry['size']
        assert ms.file_sha256(code / entry['path']) == entry['sha256']
    url = ms._source_url(nano['sources']['modelscope'], 'Qwen3-0.6B/model.safetensors')
    assert '/Qwen/Qwen3-0.6B/repo?' in url and 'FilePath=model.safetensors' in url


def test_cancel_keeps_partial_for_resume(tmp):
    model = manifest()['models'][0]
    cancel = threading.Event()

    def progress(event):
        if event.get('bytes_done', 0) > 100_000:
            cancel.set()
    try:
        run(model, tmp, FakeFetcher(PAYLOAD), cancel=cancel, progress=progress)
        raise AssertionError('cancel ignored')
    except ms.Cancelled:
        pass
    assert (tmp / '.sensevoice-small.partial' / 'model.pt.part').stat().st_size > 0


# pytest adapter: give each test a fresh temp dir
try:
    import pytest

    @pytest.fixture
    def tmp(tmp_path):
        return tmp_path
except ImportError:  # standalone runner below
    pass

if __name__ == '__main__':
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith('test_') and callable(fn)]
    for name, fn in tests:
        with tempfile.TemporaryDirectory() as folder:
            fn(Path(folder))
        print('ok  ', name)
    print(f'{len(tests)} passed')
