"""First-run setup for the isolated trial only; no foreign config import."""
import json,os
from pathlib import Path
FIELDS={'asr_python':False,'nano_model':True,'nano_code':True}
def save_first_engine(path,payload):
    if os.environ.get('SOUNDQUILL_ASR_TRIAL')!='20261017':raise ValueError('此入口仅供独立试用版首次配置。')
    if not isinstance(payload,dict) or set(payload)!=set(FIELDS):raise ValueError('请只填写Python、Nano模型和模型代码三个路径。')
    clean={}
    for key,directory in FIELDS.items():
        value=payload[key]
        if not isinstance(value,str) or not value.strip() or len(value)>4096:raise ValueError('本地引擎路径无效。')
        target=Path(value.strip())
        if not target.is_absolute() or not (target.is_dir() if directory else target.is_file()):raise ValueError('指定的本地引擎路径不存在或类型不符。')
        clean[key]=str(target)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with path.open('x',encoding='utf-8') as output:json.dump(clean,output,ensure_ascii=False,indent=2)
    except FileExistsError:raise ValueError('本试用版已有本地引擎配置，原文件保留，未覆盖。') from None
    return {'saved':True,'note':'仅保存三个本地路径；尚未执行识别。请重新检测本地转写。'}
