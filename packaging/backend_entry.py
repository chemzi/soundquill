"""PyInstaller entry; keep console pipes, while Tauri hides the helper window."""
import sys
if len(sys.argv)>1 and sys.argv[1]=='summary-worker':
    sys.argv.pop(1)
    from backend.summary_worker import main
else:
    from backend.desktop import main
raise SystemExit(main())
