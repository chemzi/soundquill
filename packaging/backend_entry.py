"""PyInstaller entry; keep console pipes, while Tauri hides the helper window."""
import sys
import os
_trace_stream = None
if os.environ.get('SOUNDQUILL_ASR_TRACE_STACK') == '1' and os.environ.get('SOUNDQUILL_DIAGNOSTICS_DIR'):
    # Explicitly enabled only for isolated diagnostics, never normal app use.
    import faulthandler
    from pathlib import Path
    _trace_root = Path(os.environ['SOUNDQUILL_DIAGNOSTICS_DIR'])
    _trace_root.mkdir(parents=True, exist_ok=True)
    _trace_stream = (_trace_root/'backend-stacks.txt').open('a', encoding='utf-8')
    faulthandler.enable(file=_trace_stream, all_threads=True)
    faulthandler.dump_traceback_later(20, repeat=True, file=_trace_stream, exit=False)
if len(sys.argv)>1 and sys.argv[1]=='summary-worker':
    sys.argv.pop(1)
    from backend.summary_worker import main
else:
    from backend.desktop import main
try:
    raise SystemExit(main())
finally:
    if _trace_stream is not None:
        faulthandler.cancel_dump_traceback_later()
        faulthandler.disable()
        _trace_stream.flush(); os.fsync(_trace_stream.fileno()); _trace_stream.close()
