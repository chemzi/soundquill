import json
import os
import shutil
import sys
import uuid
from pathlib import Path
from .initialization import initialize_default,validated_config,RuntimeSetupError

ROOT = Path(__file__).resolve().parents[1]
APP_HOME = Path(os.environ.get('SOUNDQUILL_APP_HOME',Path(os.environ.get('LOCALAPPDATA',str(ROOT)))/'SoundQuill-R11')) if getattr(sys,'frozen',False) else ROOT
DATA = Path(os.environ.get('SOUNDQUILL_DATA_DIR', APP_HOME / 'data'))
ASR_WORKER = ROOT/'workers/asr_worker.py' if getattr(sys,'frozen',False) else ROOT/'backend/asr_worker.py'

def runtime_config_path():
    return Path(os.environ.get('SOUNDQUILL_CONFIG_PATH', APP_HOME/'runtime.json' if getattr(sys,'frozen',False) else ROOT/'.local-runtime.json'))

def runtime_config_state():
    path = runtime_config_path()
    if os.environ.get('SOUNDQUILL_ASR_TRIAL')=='20261017' and not os.environ.get('SOUNDQUILL_CONFIG_PATH'):
        from .trial_engine import discover_engine
        candidates=[]
        base=os.environ.get('SOUNDQUILL_ENGINE_HINTS_HOME')
        if base and Path(base).is_absolute():
            candidates.extend([(Path(base)/'SoundQuill-R11/runtime.json','原版已配置的引擎'),(Path(base)/'SoundQuill/runtime.json','旧版引擎提示')])
        candidates.append((ROOT/'runtime-hints.json','程序内引擎提示'))
        return discover_engine(path,candidates)
    if path.exists():return validated_config(path),{}
    if os.environ.get('SOUNDQUILL_CONFIG_PATH'):
        raise RuntimeSetupError('指定的本地转写配置尚未准备好。请恢复已有环境后重新检测；不会覆盖指定配置。')
    legacy=Path(os.environ.get('LOCALAPPDATA',str(ROOT)))/'SoundQuill/runtime.json'
    return initialize_default(path,[legacy,ROOT/'runtime-hints.json']),{}

def runtime_config():
    return runtime_config_state()[0]

MODEL_MANIFEST = ROOT/'packaging/models.manifest.json'
MODELS_ROOT = Path(os.environ.get('SOUNDQUILL_MODELS_DIR', APP_HOME/'models'))

def model_config_hints():
    """Other runtime.json-style files whose model paths may be reused (read-only)."""
    base=Path(os.environ.get('SOUNDQUILL_ENGINE_HINTS_HOME') or os.environ.get('LOCALAPPDATA',str(ROOT)))
    hints=[(base/'SoundQuill-R11/runtime.json','previous-install'),(base/'SoundQuill/runtime.json','legacy-install'),
           (ROOT/'runtime-hints.json','bundled-hints')]
    if not os.environ.get('SOUNDQUILL_CONFIG_PATH'):
        hints.append((ROOT/'.local-runtime.json','developer-config'))
    current=runtime_config_path()
    return [(path,origin) for path,origin in hints if path!=current]

def worker_config_snapshot(config,folder):
    if os.environ.get('SOUNDQUILL_ASR_TRIAL')!='20261017':return runtime_config_path()
    from .trial_engine import engine_fields,_create_engine_file
    path=Path(folder)/('engine-runtime-'+uuid.uuid4().hex+'.json')
    _create_engine_file(path,engine_fields(config))
    return path

def binary(name):
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f'未找到 {name}，请配置本地 ffmpeg。')
    return found
