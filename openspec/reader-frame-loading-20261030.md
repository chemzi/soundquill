# Local reader-frame initialization and recovery

This is a source/offline candidate after b3a1118. The running 1420 service, user
projects, analysis tasks, provider configuration and credentials are untouched.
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
