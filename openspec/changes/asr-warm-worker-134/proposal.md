## Why

On 1.3.4 (0502ec1), collapsing the library outside the reader gives the remaining workspace a zero-width grid column. Long media preparation also writes full packet logs and pays the ASR model startup cost on every task.

## What Changes

- Repair the collapsed home and processing layouts and preserve library keyboard and reading-drawer focus.
- Stream packet validation, retain exact SHA-256 verification with larger reads, prefer native Tauri media drops, and expose attempt-scoped ASR stages.
- Use one serial offline ASR session, with verified process ownership, attempt isolation and bounded idle lifetime.
- Verify and rebuild the existing 1.3.4 installer identity from a local commit.

## Capabilities

### New Capabilities

- `asr-warm-worker`: Reusable local ASR with observable stages and owned shutdown.
- `desktop-media-intake`: Collapsible workspace, native drop intake and streamed preparation checks.

### Modified Capabilities

None.

## Impact

The backend ASR launch boundary, media preparation, desktop intake, Chromium fixture and candidate build are affected. The requested branch is `release/1.3.2-desktop`. Work order 7 explicitly approves plan B and implementation, verification, local commit and repackaging. Existing running instances, external engine source, production data and Git remotes are outside scope.
