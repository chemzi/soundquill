"""Atomic, source-bound ASR chunks. No model imports or credential fields."""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

VERSION = 1

def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode('utf-8')

def file_sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def model_identity(folder):
    """Bind checkpoints to local model bytes, even if its revision is unknown."""
    root=Path(folder)
    if not root.is_dir():
        raise ValueError('本地模型目录不存在，离线模式不会下载模型。')
    files={}
    for path in sorted(root.rglob('*')):
        relative=path.relative_to(root)
        if path.is_file() and not any(part.startswith('.') for part in relative.parts):
            files[relative.as_posix()]={'size':path.stat().st_size,'sha256':file_sha(path)}
    if not files:
        raise ValueError('本地模型目录为空，未复用检查点。')
    return hashlib.sha256(encode(files)).hexdigest()

def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('wb') as target:
            target.write(encode(value))
            target.flush()
            os.fsync(target.fileno())
        for attempt in range(20):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as error:
                # Windows readers may briefly omit FILE_SHARE_DELETE. Preserve
                # atomic replacement and the old record; never unlink it first.
                if os.name!='nt' or getattr(error,'winerror',None) not in (5,32,33) or attempt==19:
                    raise
                time.sleep(min(.01*(attempt+1),.05))
    finally:
        temporary.unlink(missing_ok=True)

def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None

def active_attempt(folder, attempt_id):
    lease = read_json(Path(folder) / 'asr_attempt.json')
    cancellation = read_json(Path(folder) / 'asr_cancel.json')
    return bool(lease and lease.get('attempt_id') == attempt_id and
                not (cancellation and cancellation.get('attempt_id') == attempt_id))

def require_active(folder, attempt_id):
    if not active_attempt(folder, attempt_id):
        raise InterruptedError('本次转写已取消或已被新的继续请求取代。')

def cancel_attempt(folder, attempt_id):
    if attempt_id:
        atomic_json(Path(folder) / 'asr_cancel.json', {'attempt_id': attempt_id})

class ChunkStore:
    def __init__(self, folder, descriptor, *, attach_signature=None):
        self.descriptor = descriptor
        self.signature = hashlib.sha256(encode({'version': VERSION, **descriptor})).hexdigest()
        self.root = Path(folder) / 'asr-checkpoints' / self.signature
        manifest = {'version': VERSION, 'signature': self.signature, 'descriptor': descriptor}
        existing = read_json(self.root / 'manifest.json')
        if attach_signature is not None:
            if attach_signature != self.signature or existing != manifest:
                raise ValueError('分片与当前转写检查点不匹配。')
            return
        if existing is not None and existing != manifest:
            raise ValueError('转写检查点来源或模型配置不匹配。旧文件已保留。')
        if existing is None:
            atomic_json(self.root / 'manifest.json', manifest)
        atomic_json(Path(folder) / 'asr_checkpoint_current.json', {'signature': self.signature})

    def load(self, index, begin, frames, rate):
        record = read_json(self.root / f'chunk-{index:06d}.json')
        if not isinstance(record, dict):
            return None
        chunk = record.get('chunk')
        if not isinstance(chunk, dict):
            return None
        expected = (self.signature, index, begin, frames, rate)
        actual = tuple(record.get(key) for key in ('signature', 'index', 'begin_frame', 'frames', 'sample_rate'))
        if actual != expected or record.get('sha256') != hashlib.sha256(encode(chunk)).hexdigest():
            return None
        if chunk.get('offset') != begin / rate or chunk.get('duration') != frames / rate or 'output' not in chunk:
            return None
        return chunk

    def save(self, index, begin, frames, rate, output):
        chunk = {'offset': begin / rate, 'duration': frames / rate, 'output': output}
        record = {'signature': self.signature, 'index': index, 'begin_frame': begin,
                  'frames': frames, 'sample_rate': rate, 'chunk': chunk,
                  'sha256': hashlib.sha256(encode(chunk)).hexdigest()}
        atomic_json(self.root / f'chunk-{index:06d}.json', record)
        return chunk

    def engine(self, value=None):
        path = self.root / 'engine.json'
        if value is not None:
            atomic_json(path, {'signature': self.signature, 'engine': value})
        record = read_json(path)
        return record.get('engine') if isinstance(record, dict) and record.get('signature') == self.signature else None

def durable_count(folder):
    current = read_json(Path(folder) / 'asr_checkpoint_current.json')
    signature = (current or {}).get('signature', '')
    if not isinstance(signature, str) or len(signature) != 64 or any(c not in '0123456789abcdef' for c in signature):
        return 0
    root = Path(folder) / 'asr-checkpoints' / signature
    count = 0
    for path in root.glob('chunk-*.json'):
        record = read_json(path)
        if isinstance(record, dict) and record.get('signature') == signature and isinstance(record.get('chunk'), dict):
            if record.get('sha256') == hashlib.sha256(encode(record['chunk'])).hexdigest():
                count += 1
    return count

class ProgressWatchdog:
    """A growing job may run indefinitely; a stalled phase may not."""
    def __init__(self, now, attempt_id, startup_seconds=180, chunk_seconds=120):
        self.attempt_id = attempt_id
        self.last_progress = now
        self.phase = 'starting_worker'
        self.completed = 0
        self.chunk_index = None
        self.worker_pid = None
        self.startup_seconds, self.chunk_seconds = startup_seconds, chunk_seconds

    def observe(self, now, stage=None, progress=None):
        changed = False
        if isinstance(stage, dict) and stage.get('attempt_id') == self.attempt_id:
            phase, index, pid = stage.get('stage'), stage.get('chunk_index'), stage.get('pid')
            if phase in ('worker_entry', 'fingerprinting', 'imports', 'imports_complete', 'cuda_ready',
                         'model_loading', 'model_loaded', 'chunk_inference', 'chunk_completed',
                         'waiting_secondary', 'serializing', 'completed'):
                if phase != self.phase or pid != self.worker_pid or (phase == 'chunk_inference' and index != self.chunk_index):
                    self.phase, self.chunk_index, self.worker_pid = phase, index, pid
                    changed = True
        if isinstance(progress, dict) and progress.get('attempt_id') == self.attempt_id:
            completed = progress.get('completed_chunks')
            if type(completed) is int and completed > self.completed:
                self.completed = completed
                changed = True
        if changed:
            self.last_progress = now
        limit = self.chunk_seconds if self.phase in ('chunk_inference', 'chunk_completed') else self.startup_seconds
        if now - self.last_progress > limit:
            raise TimeoutError(f'ASR阶段持续无进展：{self.phase}；已完成{self.completed}段，检查点保留，可继续。')
