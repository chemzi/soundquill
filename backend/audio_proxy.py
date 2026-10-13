"""Optional audio asset with independent process ownership; never an ASR input."""
import hashlib
import json
import math
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from .asr_checkpoint import atomic_json, encode, file_sha, read_json
from .external_process import spawn

LIMIT_BPS = 320000
TARGET_BPS = 256000
ACTIVE = {'queued', 'encoding', 'validating', 'cancelling'}

def selected_rate(media):
    stream = next((s for s in media.get('streams', []) if s.get('codec_type') == 'audio'), None)
    if stream is None:
        raise ValueError('没有所选音轨。')
    index = stream.get('index')
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError('所选音轨身份未确认。')
    raw = stream.get('bit_rate')
    # Reject floats, bools, signs, whitespace, N/A and format-level estimates.
    rate = int(str(raw)) if not isinstance(raw, bool) and str(raw).isascii() and str(raw).isdigit() else None
    return index, rate if rate and rate > 0 else None

class AudioProxyService:
    def __init__(self, binary, *, launcher=spawn):
        self.binary = binary
        self.launcher = launcher
        self.lock = threading.RLock()
        self.slot = threading.Lock()
        self.tasks = {}
        self.live = []  # Includes obsolete generations until their owned work exits.
        self.closed = False

    def _set(self, task, state, **fields):
        with self.lock:
            if self.tasks.get(task['key']) is not task:
                return False
            if state == 'ready' and task['cancel'].is_set():
                return False
            task['public'].update(state=state, **fields)
            try:
                atomic_json(task['folder'] / 'audio_proxy.json', task['public'])
            except OSError:
                task['public'].update(state='failed', error='轻量音轨状态无法保存，原音轨保留。')
                return False
            return True

    def snapshot(self, folder):
        folder = Path(folder)
        key = str(folder.resolve())
        with self.lock:
            task = self.tasks.get(key)
            if task:
                return dict(task['public'])
        value = read_json(folder / 'audio_proxy.json')
        if isinstance(value, dict) and value.get('state') == 'ready':
            return {**value, 'state': 'unverified'}  # A new process has not validated the cache yet.
        if isinstance(value, dict) and value.get('state') in ACTIVE:
            return {**value, 'state': 'interrupted'}
        return value if isinstance(value, dict) else None

    def start(self, folder, source, media, preparation, input_media):
        folder, source, input_media = Path(folder), Path(source), Path(input_media)
        index, rate = selected_rate(media)
        key = str(folder.resolve())
        public = {'generation': uuid.uuid4().hex, 'selected_stream_index': index,
                  'source_bit_rate': rate, 'limit_bit_rate': LIMIT_BPS, 'policy_version': 1,
                  'asset_only': True, 'asr_input_unchanged': True}
        task = {'key': key, 'folder': folder, 'source': source, 'input': input_media,
                'preparation': preparation, 'cancel': threading.Event(), 'process': None,
                'thread': None, 'public': public}
        with self.lock:
            if self.closed:
                return None
            previous = self.tasks.get(key)
            if previous:
                previous['cancel'].set()
            self.tasks[key] = task
        if preparation.get('strategy', {}).get('stream_index') != index:
            self._set(task, 'failed', error='所选音轨与完整性准备不一致，原音轨保留。')
        elif rate is None:
            self._set(task, 'unknown')
        elif rate <= LIMIT_BPS:
            self._set(task, 'reused')
        else:
            with self.lock:
                if self.closed or self.tasks.get(key) is not task:
                    self._set(task, 'cancelled')
                    return self.snapshot(folder)
                if not self._set(task, 'queued'):
                    return self.snapshot(folder)
                task['thread'] = threading.Thread(target=self._work, args=(task,), daemon=True)
                self.live.append(task)
                task['thread'].start()
        return self.snapshot(folder)

    def cancel(self, folder):
        with self.lock:
            task = self.tasks.get(str(Path(folder).resolve()))
            if task and task['public'].get('state') in ACTIVE:
                task['cancel'].set()
                self._set(task, 'cancelling')

    def shutdown(self):
        with self.lock:
            self.closed = True
            tasks = list(self.live)
            for task in tasks:
                task['cancel'].set()
        for task in tasks:
            thread = task.get('thread')
            if thread:
                thread.join(10)
            process = task.get('process')
            if process and process.poll() is None:
                process.kill()
                process.wait(5)
                thread.join(2)

    def _cached(self, root, binding, expected_duration):
        """Malformed receipts are misses, not failures of a fresh generation."""
        try:
            saved = read_json(root / 'receipt.json')
            if not isinstance(saved, dict):
                return None
            name, rate, duration = saved.get('output_file'), saved.get('verified_bit_rate'), saved.get('duration_s')
            if (not isinstance(name, str) or len(name) != 45 or not name.endswith('/complete.m4a')
                    or any(c not in '0123456789abcdef' for c in name[:32])
                    or isinstance(rate, bool) or not isinstance(rate, int) or not 0 < rate <= LIMIT_BPS
                    or isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration)
                    or abs(duration - expected_duration) > .25 or saved.get('binding') != binding
                    or saved.get('complete_decode_verified') is not True):
                return None
            target = root / name
            if not target.is_file() or saved.get('output_sha256') != file_sha(target):
                return None
            return saved
        except (OSError, ValueError, TypeError, OverflowError):
            return None

    def _check(self, task):
        with self.lock:
            if task['cancel'].is_set() or self.closed or self.tasks.get(task['key']) is not task:
                raise InterruptedError('代理处理已停止。')

    def _command(self, task, command, log, timeout):
        self._check(task)
        with Path(log).open('wb') as output:
            process = self.launcher(command, external=True, stdin=subprocess.DEVNULL,
                                    stdout=output, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            with self.lock:
                task['process'] = process
            deadline = time.monotonic() + timeout
            try:
                while process.poll() is None:
                    self._check(task)
                    if time.monotonic() > deadline:
                        raise TimeoutError('代理处理超时。')
                    time.sleep(.05)
                self._check(task)
                if process.returncode:
                    raise RuntimeError('代理工具退出失败。')
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(5)
                with self.lock:
                    task['process'] = None
        return Path(log)

    def _work(self, task):
        acquired = False
        try:
            while not acquired:
                self._check(task)
                acquired = self.slot.acquire(timeout=.05)
            self._check(task)
            preparation = task['preparation']
            if file_sha(task['source']) != preparation['source_sha256']:
                raise ValueError('原媒体已变化。')
            input_sha = file_sha(task['input'])
            expected_input = preparation.get('playback_sha256') if task['input'] != task['source'] else preparation['source_sha256']
            if input_sha != expected_input:
                raise ValueError('代理输入与完整性准备不一致。')
            recovered = task['input'] != task['source']
            # The guarded wrap32 recovery has exactly one audio track, remuxed second.
            mapped_index = 1 if recovered else task['public']['selected_stream_index']
            binding = {'source_sha256': preparation['source_sha256'], 'input_sha256': input_sha,
                       'preparation_id': preparation['preparation_id'], 'stream_index': task['public']['selected_stream_index'],
                       'mapped_stream_index': mapped_index, 'source_bit_rate': task['public']['source_bit_rate'],
                       'policy_version': 1, 'codec': 'aac', 'target_bit_rate': TARGET_BPS}
            identity = hashlib.sha256(encode(binding)).hexdigest()
            root = task['folder'] / 'audio-proxy' / identity
            root.mkdir(parents=True, exist_ok=True)
            receipt = root / 'receipt.json'
            saved = self._cached(root, binding, preparation['duration_s'])
            if saved:
                self._check(task)
                self._set(task, 'ready', identity=identity, verified_bit_rate=saved['verified_bit_rate'],
                          duration_s=saved['duration_s'], cache_reused=True)
                return
            attempt = root / task['public']['generation']
            attempt.mkdir(exist_ok=False)
            temp = attempt / 'proxy.m4a'
            if not self._set(task, 'encoding'):
                return
            self._command(task, [self.binary('ffmpeg'), '-v', 'error', '-nostdin', '-y', '-i', str(task['input']),
                                '-map', f'0:{mapped_index}', '-vn', '-c:a', 'aac', '-b:a', str(TARGET_BPS),
                                '-threads', '1', '-map_metadata', '-1', '-movflags', '+faststart', str(temp)],
                          attempt / 'encoding.log', 600)
            self._set(task, 'validating')
            probe = self._command(task, [self.binary('ffprobe'), '-v', 'error', '-show_streams', '-show_format',
                                        '-of', 'json', str(temp)], attempt / 'probe.json', 30)
            result = json.loads(probe.read_text(encoding='utf-8'))
            output_index, rate = selected_rate(result)
            stream = next(s for s in result['streams'] if s.get('codec_type') == 'audio')
            duration = float(stream.get('duration', 'nan'))
            start_time = float(stream.get('start_time', 'nan'))
            if (len(result['streams']) != 1 or output_index != 0 or stream.get('codec_name') != 'aac'
                    or rate is None or rate > LIMIT_BPS or not math.isfinite(duration)
                    or abs(duration - preparation['duration_s']) > .25
                    or not math.isfinite(start_time) or abs(start_time) > .01):
                raise ValueError('代理码率或首尾时间轴未通过校验。')
            # Full decode catches truncated/invalid packets; no model or ASR invoked.
            self._command(task, [self.binary('ffmpeg'), '-v', 'error', '-xerror', '-nostdin', '-i', str(temp),
                                '-map', '0:0', '-f', 'null', '-'], attempt / 'decode.log', 300)
            if file_sha(task['source']) != binding['source_sha256'] or file_sha(task['input']) != input_sha:
                raise ValueError('原媒体在代理处理期间变化。')
            self._check(task)
            target = attempt / 'complete.m4a'
            saved = {'binding': binding, 'output_file': task['public']['generation'] + '/complete.m4a',
                     'output_sha256': file_sha(temp), 'verified_bit_rate': rate,
                     'duration_s': duration, 'complete_decode_verified': True}
            # Publish under the generation lock, excluding cancellation and replacement.
            with self.lock:
                self._check(task)
                temp.replace(target)
                atomic_json(receipt, saved)
                self._set(task, 'ready', identity=identity, verified_bit_rate=rate, duration_s=duration, cache_reused=False)
        except InterruptedError:
            self._set(task, 'cancelled')
        except Exception:
            self._set(task, 'failed', error='轻量音轨未通过生成或校验，原音轨保留。')
        finally:
            if acquired:
                self.slot.release()
            with self.lock:
                self.live = [owned for owned in self.live if owned is not task]
