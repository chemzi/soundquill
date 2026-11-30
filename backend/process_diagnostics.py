"""Local process boundaries only; never store argv, environment or task text."""
import json
import os
import time
from pathlib import Path

STAGES = {'probing', 'extracting', 'transcribing', 'summarizing',
          'checking_audio_integrity', 'checking_playback_integrity'}
EVENTS = {'creating', 'created', 'launch_failed', 'attempt_ready', 'exited', 'exit_unconfirmed'}
REASONS = {'starting', 'spawn_error', 'state_error', 'normal_exit', 'nonzero_exit', 'cancelled',
           'cancel_requested', 'timeout', 'session_stopped', 'invalid_stdout'}

def record(folder, stage, event, *, pid=None, exit_code=None, reason='starting'):
    row = {
        'timestamp_unix_ms': int(time.time() * 1000),
        'stage': stage if stage in STAGES else 'unknown',
        'event': event if event in EVENTS else 'unknown',
        'reason': reason if reason in REASONS else 'unknown',
        'pid': pid if type(pid) is int and pid > 0 else None,
        'exit_code': exit_code if type(exit_code) is int else None,
    }
    try:
        with (Path(folder) / 'process-events.jsonl').open('a', encoding='utf-8') as target:
            target.write(json.dumps(row) + '\n')
            target.flush()
            os.fsync(target.fileno())
    except OSError:
        pass  # Diagnostics cannot prevent processing or cleanup.
