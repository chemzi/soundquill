"""Reuse validated local engine paths; initialize only a missing default file."""
import json
from pathlib import Path
ENGINE_FIELDS=('asr_python','nano_model','nano_code','sensevoice_model','nano_revision','sensevoice_revision','api_python')
REQUIRED={'asr_python':('本地 Python',False),'nano_model':('中文转写模型',True),'nano_code':('模型运行代码',True)}
class RuntimeSetupError(RuntimeError):pass
def validated_config(path):
    try:value=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):raise RuntimeSetupError('已有本地转写配置无法读取。原文件已保留，请恢复已有环境后重新检测。') from None
    if not isinstance(value,dict):raise RuntimeSetupError('已有本地转写配置格式无效。原文件已保留，请恢复已有环境后重新检测。')
    for key,(label,directory) in REQUIRED.items():
        entry=value.get(key)
        if not isinstance(entry,str) or not entry or not (Path(entry).is_dir() if directory else Path(entry).is_file()):
            raise RuntimeSetupError(f'已有本地转写配置无法使用：{label}未找到。原配置已保留，请恢复已有环境后重新检测。')
    return value
def initialize_default(path,candidates):
    path=Path(path)
    if path.exists():return validated_config(path)
    for source in candidates:
        source=Path(source)
        if source==path or not source.is_file():continue
        try:value=validated_config(source)
        except RuntimeSetupError:continue
        engine={key:value[key] for key in ENGINE_FIELDS if key in value}
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with path.open('x',encoding='utf-8') as output:json.dump(engine,output,ensure_ascii=False,indent=2)
        except FileExistsError:return validated_config(path)
        return engine
    raise RuntimeSetupError('未检测到可复用的本地转写环境。请先完成已有转写工具的模型准备，再点击“重新检测本地转写”。听见不会自动下载模型。')
