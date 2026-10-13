"""Generate local, non-secret engine hints; never include credentials or models."""
import argparse,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.initialization import ENGINE_FIELDS,validated_config,RuntimeSetupError
def main():
    parser=argparse.ArgumentParser();parser.add_argument('target');parser.add_argument('--source');parser.add_argument('--empty',action='store_true');args=parser.parse_args()
    target=Path(args.target)
    if args.empty:
        sources=[]
    elif args.source:
        sources=[Path(args.source)]
        if not sources[0].is_file():raise RuntimeError('Explicit engine hint source is missing; no fallback configuration is read.')
    else:
        sources=[Path(os.environ.get('LOCALAPPDATA',str(ROOT)))/'SoundQuill/runtime.json',ROOT/'.local-runtime.json']
        common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
        if not common.is_absolute():common=ROOT/common
        sources.append(common.resolve().parent/'.local-runtime.json')
    hints={}
    for source in sources:
        if not source.is_file():continue
        try:config=validated_config(source)
        except RuntimeSetupError:
            if args.source:raise
            continue
        hints={key:config[key] for key in ENGINE_FIELDS if key in config};break
    target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(hints,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'local_engine_hints_available':bool(hints),'credentials_included':False,'models_copied':False}))
if __name__=='__main__':main()
