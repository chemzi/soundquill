"""Reuse validated local engine paths; initialize only a missing default file."""
import json
from pathlib import Path
from .model_setup import check_model_dir

ENGINE_FIELDS=('asr_python','nano_model','nano_code','sensevoice_model','nano_revision','sensevoice_revision','api_python')
REQUIRED={'asr_python':('本地 Python',False)}
SENSEVOICE_REQUIRED_FILES=('model.pt','config.yaml','am.mvn','chn_jpn_yue_eng_ko_spectok.bpe.model')
# At least one engine must be complete. SenseVoiceSmall is the default; Fun-ASR-Nano is optional.
ENGINES={'sensevoice':{'sensevoice_model':('SenseVoiceSmall 模型',True)},
         'nano':{'nano_model':('中文转写模型',True),'nano_code':('模型运行代码',True)}}
class RuntimeSetupError(RuntimeError):pass
def _present(value,key,directory):
    entry=value.get(key)
    if isinstance(entry,str) and key=='sensevoice_model':
        return check_model_dir(entry,{'required_files':SENSEVOICE_REQUIRED_FILES})[0]
    return isinstance(entry,str) and bool(entry) and (Path(entry).is_dir() if directory else Path(entry).is_file())
def available_engines(value):
    """Configured engines in preference order, with a complete SenseVoice model first."""
    return [name for name,fields in ENGINES.items() if all(_present(value,key,directory) for key,(label,directory) in fields.items())]
def validated_config(path):
    try:value=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):raise RuntimeSetupError('已有本地转写配置无法读取。原文件已保留，请恢复已有环境后重新检测。') from None
    if not isinstance(value,dict):raise RuntimeSetupError('已有本地转写配置格式无效。原文件已保留，请恢复已有环境后重新检测。')
    for key,(label,directory) in REQUIRED.items():
        if not _present(value,key,directory):
            raise RuntimeSetupError(f'已有本地转写配置无法使用：{label}未找到。原配置已保留，请恢复已有环境后重新检测。')
    if not available_engines(value):
        # Name the first missing path of the engine the user tried to configure (Nano if any Nano key is set).
        engine='nano' if any(value.get(key) for key in ENGINES['nano']) and not value.get('sensevoice_model') else 'sensevoice'
        label=next(label for key,(label,directory) in ENGINES[engine].items() if not _present(value,key,directory))
        raise RuntimeSetupError(f'已有本地转写配置无法使用：{label}未找到。原配置已保留，请恢复已有环境或在“语音模型”中重新检测/下载。')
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
    raise RuntimeSetupError('未检测到可复用的本地转写环境。请在“语音模型”中检测已有模型，或经你同意后下载 SenseVoiceSmall；听见不会自动下载模型。')
