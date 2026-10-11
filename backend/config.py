import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'

def runtime_config():
    path = ROOT / '.local-runtime.json'
    if not path.exists():
        raise RuntimeError('请先配置本地 ASR Python 与模型路径。见用户测试说明。')
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    for key in ('asr_python', 'nano_model', 'nano_code'):
        if not config.get(key) or not Path(config[key]).exists():
            raise RuntimeError(f'本地运行配置缺失或路径不可用：{key}')
    return config

def binary(name):
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f'未找到 {name}，请配置本地 ffmpeg。')
    return found
