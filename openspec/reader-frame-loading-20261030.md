# Local reader-frame initialization and recovery

The base implementation is a798cd4, deployed on 1420 on 2026-10-30. The
2026-11-01 diagnostic addition below is source/offline only and not enabled.
User projects, analysis tasks, provider configuration and credentials are untouched.
The earlier persistent Chrome blank has no established underlying root cause;
these changes provide bounded feedback and local recovery, not a causal claim.

- Source GET completion is distinct from document ready. The host shows source
  loading, document loading, initialization, ready, timeout or initialization
  error. Document and initialization stages each have a 15-second local timer;
  the document timer begins before load, so a navigation that never loads can
  still time out. This does not change any model/request/analysis timeout.
- Every mount has a fresh attempt identity; every load has a fresh initialization
  identity. Both directions carry sourceRevision/frameAttempt/initId as well as
  the existing channel. The host verifies current window, origin, channel and the
  latest source revision before actions, including the pre-React-commit window.
  A stale frame, source, acknowledgment, error or queued timer cannot settle the
  current attempt. A late valid acknowledgment may settle its own timed-out frame.
- The build-reader template generates the initialization handler. Duplicate
  initialization for the same attempt/source only updates the load identity and
  acknowledges existing content; it does not rerender or reset reading state.
  Initialization failure returns only a fixed local error and matching identity.
- Recovery is available only after timeout/error. It creates a new local iframe
  mount, never invokes refresh/ensure/start/cancel, and preserves latest source,
  applied analysis, automatic-admission state and queued source location. Repeated
  clicks during loading are ignored. An uninitialized frame has no guaranteed
  reading position to recover; this does not promise a full reading-session
  snapshot across a failed iframe reload. A valid queued location is delivered
  once to the new ready frame. Existing ready documents are not reloaded by GETs.
- Unmount/source change disposes the old local timer. Notices do not overwrite
  model errors or mark an analysis complete. No production data migration, new
  dependency, external request, retry budget, permission or credential change.

Validation is bounded: pure timers/identity cases plus actual component handlers,
generated-entry handshake and prior read-order/evidence tests. A test-owned 1540
browser fixture holds its first reader.html response, then serves the real build
after the visible recovery button is clicked. It has no provider/database/user
data, rejects generation routes, and records frame GETs and mutation counters.
Browser evidence is synthetic; fake timers prove the 15-second boundary, while
browser observation proves notices/actions, not a real-world latency guarantee.

The prior partial-status panel correction remains: top “重试未完成” triggers start,
not a read-only panel. Hidden summary text is not visibility evidence. This change
does not alter that separate product decision or use it for browser acceptance.
Deployment still requires explicit scope review, idle/data/rollback checks and a
coordinated host/reader asset switch, followed by runtime browser checks. No real
LLM quality/latency or resolution of the original intermittent blank is claimed.

## 2026-11-01: approved bounded diagnostic addition

Scope: preserve the pre-timeout stage, latest fixed error code and a bounded local
timeline. No render repair, new request, timeout/retry change, model call, server
start or deployment. Existing document-maintenance edits remain untouched.

The real Chrome observation used the existing original video once. It naturally
timed out with an empty reader, then one visible local recovery restored the
matching document, four source units and directory 04/4. The completed panel was
actually visible with 13 ready, active 0 and waiting 0. Those are saved task states,
not a new semantic-quality result. The supported read-only tool did not expose
Performance; no alternate injection was attempted. Observation timestamps include
tool overhead and cannot establish precise load or recovery latency. Evidence:
`../../evidence/reader-observation-20261101/ui-observation.json` and its local-only
private screenshots. The first-load cause remains unknown.

Diagnostic contract:

- Keep the existing `phase: ready` protocol for compatibility, label it as a valid
  initialization acknowledgement, and always report actual presentation as
  `unknown`. Do not infer paint, source visibility or pixel readiness from an ACK.
- Record document loading, document load, initialize sent, valid ready, timeout,
  fixed frame/initialization errors and local recovery. Store only fixed codes,
  local attempt/load counters, phase and monotonic elapsed milliseconds. Never
  retain a source payload, filename, URL, exception string, credential or response.
- Preserve the stage before changing phase to timeout. Recovery increments the
  attempt counter; its preceding error keeps the original attempt/load numbers.
  Only matching identity can record initialize sent or acknowledge ready/error.
  Ignore stale callbacks/messages and duplicate send markers without appending.
- Retain at most 24 events in memory for the current source session. Snapshot
  copies cannot mutate retained data. Dispose/source change clears diagnostics;
  reads and successful ACKs do not erase the latest error within that session.
- Expose a native, collapsed local-record details element only after an error.
  Keep it available after recovery, with the current phase, original error attempt
  and explicit unverified-presentation label. It performs no network operation and
  is not a new analysis/retry entry point. Do not send diagnostics or persist them.

Engineering-standard draft for this narrow change (no repository-wide standard
file currently exists): preserve existing identity/permission gates and timeout
semantics; keep diagnostics local, bounded and payload-free; test stage retention,
recovery/source isolation and existing reading handlers; distinguish harness
checks from real browser evidence. A separate ENGINEERING_STANDARD.md is not
created or adopted by this change.

Validation: 23 targeted Node tests passed, 0 failed, using
`node --experimental-test-isolation=none --test tests/reader-frame-session.test.mjs`.
This includes six new diagnostic cases and the existing lifecycle/host/entry
regressions. The production Web build passed (97 modules, port 1420/ASR trial
parameters); it writes only the independent source build, not the running tree.
No lint/typecheck script exists; no backend change, full Python rerun or new tool
installation was needed. The first log-path setup command failed before a usable
test result was captured; the corrected command and both records are retained in
`../../evidence/reader-frame-diagnostics-20261101/`.

The same independent reviewer found no blocker in the final five-file change.
New diagnostic UI pixels, narrow-window and keyboard behavior are not verified;
component harness assertions are not a browser acceptance claim. The real
timeout/recovery evidence above applies to the running a798cd4 baseline, not to
this undeployed diagnostic addition. Historical root cause, HTML/module timing,
precise latency and actual paint remain unverified. No online model request,
runtime restart, settings/data change, deployment or publication was performed.

## 2026-11-02: isolated browser verification

The current dcaeb28 implementation was built for loopback1540 into an independent
output directory. `tests/reader-frame-browser-fixture.mjs` serves only a synthetic
source and an in-memory saved analysis. It has no provider/database/user data,
rejects generation/mutations and never forwards requests to1420. Do not use the
production build: the fixture requires a `fixture-build.json` marker with
`{"apiPort":1540}` after the1540 build.

Run with `node tests/reader-frame-browser-fixture.mjs --mode load|init --web-root
<isolated-build> --evidence <existing-evidence-folder>/counts.json`. Build first
with `VITE_SOUNDQUILL_DEV_PORT=1540`, `VITE_SOUNDQUILL_ASR_TRIAL=1` and an independent
Vite `--outDir`; no installation or production server is needed. Stop the owned
fixture through `POST /__qa/stop`, which saves counters and closes its connections.

- `load` deliberately holds the first reader HTML response. Chrome displayed the
  timeout notice and a collapsed native diagnostic details element. Keyboard
  expansion showed attempt1/init0, pre-timeout stage loading. One local recovery
  produced attempt2 and visibly rendered the synthetic source; its latest error
  still belonged to attempt1. The details could be collapsed again.
- `init` sends the first HTML without its single module entry. Chrome showed
  preparing-content, then timed out while waiting for initialization: attempt1/
  init1, with distinct document-load and initialize-sent events. One local recovery
  served the untouched normal HTML, displayed attempt2 and the synthetic source,
  and retained the original initialization timeout. Native keyboard expansion/
  collapse worked. Both cases explicitly kept actual presentation unverified in
  diagnostic text; visible body screenshots supply the separate pixel evidence.
- Each scenario made exactly2 frame GETs. Reader-start, ensure, rejected mutations
  and real provider requests were0. Ordinary reader polling is not a model-call
  count. Both owned fixture processes exited after their stop endpoint was used.
- Existing23 tests already cover attempt identity,24-event bound, repeated
  recovery and stale-message/timer isolation. They were not rerun or counted anew.
  The added fixture passed Node syntax checking, the1540 build passed97 modules,
  and the two actual browser scenarios provide the incremental validation.

Evidence is local under `../../evidence/diagnostics-browser-20261102/`: per-mode
AX summaries, inspected screenshots and counters. One early waitFor deadline and
one optional clipped-screenshot timeout are tool failures, not product failures;
full screenshots were saved. Closing the test tab returned `Not allowed`: it was
not retried or bypassed, and the tab must not be claimed closed. No production
project was faulted;1420 was neither restarted nor reconfigured. These are
simulated faults, not a reproduction or repair of the historical natural blank.
