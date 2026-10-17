"""Reuse only engine paths in the isolated trial; manual setup remains a fallback."""
import json,os,threading,uuid
from pathlib import Path
from .initialization import ENGINE_FIELDS,validated_config,RuntimeSetupError
FIELDS={'asr_python':False,'nano_model':True,'nano_code':True}
LABELS={'asr_python':'ASR Python 可执行文件','nano_model':'Nano 模型目录','nano_code':'Nano 模型代码目录'}
ENGINE_LOCK=threading.RLock()

def engine_fields(value):
    return {key:value[key] for key in ENGINE_FIELDS if key in value}

def _create_engine_file(path,value):
    created=False
    try:
        with path.open('x',encoding='utf-8') as output:
            created=True
            json.dump(value,output,ensure_ascii=False,indent=2)
    except BaseException:
        if created:path.unlink(missing_ok=True)
        raise

def discover_engine(path,candidates):
    """Candidates are explicit existing hint files, never a directory scan."""
    path=Path(path)
    with ENGINE_LOCK:
        invalid=path.exists()
        if invalid:
            try:
                value=validated_config(path)
                return value,{'engine_source':'saved','engine_fallback':False,'engine_notice':'已找到本试用版本地引擎，可直接选择音视频；无需重新手填。'}
            except RuntimeSetupError:pass
        for source,label in candidates:
            source=Path(source)
            if source==path or not source.is_file():continue
            try:value=engine_fields(validated_config(source))
            except RuntimeSetupError:continue
            if not invalid:
                path.parent.mkdir(parents=True,exist_ok=True)
                try:_create_engine_file(path,value)
                except FileExistsError:return discover_engine(path,candidates)
            notice=(f'已保存的引擎路径失效，原文件未改动；已自动使用{label}。可继续 Nano 转写，也可用手动配置修复。'
                    if invalid else f'已从{label}自动找到本地引擎，可直接选择音视频；无需手填。')
            return value,{'engine_source':label,'engine_fallback':invalid,'engine_notice':notice}
        prefix='已保存的引擎路径失效，原文件保留。' if invalid else ''
        raise RuntimeSetupError(prefix+'现有引擎提示均不可用；请展开“本地引擎（自动检测，手动兜底）”填写已有环境路径。听见不会自动下载模型。')
def save_first_engine(path,payload):
    if os.environ.get('SOUNDQUILL_ASR_TRIAL')!='20261017':raise ValueError('此入口仅供独立试用版首次配置。')
    if not isinstance(payload,dict) or set(payload)!=set(FIELDS):raise ValueError('请只填写Python、Nano模型和模型代码三个路径。')
    clean={}
    for key,directory in FIELDS.items():
        value=payload[key]
        if not isinstance(value,str) or not value.strip() or len(value)>4096:raise ValueError(LABELS[key]+'无效，请填写已有环境的完整路径。')
        value=value.strip()
        if len(value)>=2 and value[0]==value[-1] and value[0] in ('"',"'"):value=value[1:-1].strip()
        target=Path(value)
        if not target.is_absolute() or not (target.is_dir() if directory else target.is_file()):raise ValueError(LABELS[key]+'不存在或类型不符，请填写完整绝对路径。')
        clean[key]=str(target)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with ENGINE_LOCK:
        backup=None
        if path.exists():
            if not path.is_file():raise ValueError('本试用版配置路径不是文件，原路径未改动。')
            try:existing=validated_config(path)
            except RuntimeSetupError:
                backup=path.with_name(path.stem+'.invalid-'+uuid.uuid4().hex+path.suffix)
                path.rename(backup)
            else:
                if all(Path(existing[key])==Path(clean[key]) for key in FIELDS):
                    return {'saved':False,'unchanged':True,'note':'已有相同的可用引擎路径，配置保持不变。'}
                raise ValueError('本试用版已有其他可用引擎配置，原文件保留，未覆盖；可直接使用当前引擎。')
        try:_create_engine_file(path,clean)
        except BaseException:
            if backup is not None and not path.exists():backup.rename(path)
            raise
        return {'saved':True,'repaired':backup is not None,'note':'引擎路径已保存。'+('旧失效配置已更名保留。' if backup else '')}
