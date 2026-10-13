import json
import os
import shutil
import sys
from pathlib import Path
from .initialization import initialize_default,validated_config,RuntimeSetupError

ROOT = Path(__file__).resolve().parents[1]
APP_HOME = Path(os.environ.get('SOUNDQUILL_APP_HOME',Path(os.environ.get('LOCALAPPDATA',str(ROOT)))/'SoundQuill-R11')) if getattr(sys,'frozen',False) else ROOT
DATA = Path(os.environ.get('SOUNDQUILL_DATA_DIR', APP_HOME / 'data'))
ASR_WORKER = ROOT/'workers/asr_worker.py' if getattr(sys,'frozen',False) else ROOT/'backend/asr_worker.py'

def runtime_config_path():
    return Path(os.environ.get('SOUNDQUILL_CONFIG_PATH', APP_HOME/'runtime.json' if getattr(sys,'frozen',False) else ROOT/'.local-runtime.json'))

def runtime_config():
    path = runtime_config_path()
    if path.exists():return validated_config(path)
    if os.environ.get('SOUNDQUILL_CONFIG_PATH'):
        raise RuntimeSetupError('指定的本地转写配置尚未准备好。请恢复已有环境后重新检测；不会覆盖指定配置。')
    legacy=Path(os.environ.get('LOCALAPPDATA',str(ROOT)))/'SoundQuill/runtime.json'
    return initialize_default(path,[legacy,ROOT/'runtime-hints.json'])

def binary(name):
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f'未找到 {name}，请配置本地 ffmpeg。')
    return found
