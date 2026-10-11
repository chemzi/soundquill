"""Separate cancellable API-Python worker; never imports ASR/GPU/model libraries."""
import argparse,json,threading
from pathlib import Path
from backend.summary import summarize
from backend.providers import build_provider

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True);parser.add_argument('--transcript',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    config=json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
    output=Path(args.output)
    provider=None
    def progress(value):(output.parent/'summary_progress.json').write_text(json.dumps(value),encoding='utf-8')
    try:
        provider=build_provider(config)
        result=summarize(json.loads(Path(args.transcript).read_text(encoding='utf-8')),provider,threading.Event(),progress)
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        return 0
    except (RuntimeError,ValueError,TimeoutError) as error:
        print(str(error),flush=True)
        return 1
    finally:
        if provider:provider.close()

if __name__=='__main__':raise SystemExit(main())
