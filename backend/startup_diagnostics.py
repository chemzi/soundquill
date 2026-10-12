"""Startup categories only: never capture output, headers, config or task text."""
import json,os,sys,time
from pathlib import Path
STAGES={'owner_handshake','binding','api_import','lifespan_start','runtime_configuration','ready','shutdown','exception'}
REASONS={'starting','ready','owner_missing','port_in_use','runtime_unavailable','startup_timeout','lifespan_start_failed','backend_start_failed','normal_exit','PermissionError','OSError','OperationalError','JSONDecodeError','ModuleNotFoundError','ImportError','RuntimeSetupError'}
def record(stage,reason,exit_code=None):
    root=Path(os.environ.get('SOUNDQUILL_DIAGNOSTICS_DIR',Path(os.environ.get('SOUNDQUILL_DATA_DIR',Path(os.environ.get('LOCALAPPDATA',str(Path.cwd())))/'SoundQuill/data')).parent/'startup-diagnostics'))
    event={'timestamp_unix_ms':int(time.time()*1000),'stage':stage if stage in STAGES else 'unknown','reason':reason if reason in REASONS else 'unknown','exit_code':exit_code if isinstance(exit_code,int) else None}
    try:
        root.mkdir(parents=True,exist_ok=True)
        with (root/'python.jsonl').open('a',encoding='utf-8') as target:target.write(json.dumps(event)+'\n')
    except OSError:pass
