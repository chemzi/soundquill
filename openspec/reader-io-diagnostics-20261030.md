# Reader read paths and lifecycle diagnostics (2026-10-30)

This candidate changes source and offline tests only. The running 1420 instance,
user database/media, credentials, limits and paid provider are not modified.

- GET/lookup projects never saves metadata or migrates history. A read-only SQLite
  connection checks tombstones and data_version; unchanged history reuses decoded
  objects. The existing ASR gate lock retains deletion ordering.
- Published transcripts are immutable. Formal source changes replace the object or
  pass explicit save(), which invalidates its cached source revision. Old history
  computes its revision once in memory. Completed state, attempt, source revision,
  existence, permission generation and destination remain required at admission
  and publication. Equal-length source edits are not identified by length/mtime.
- Full source projection is cached by verified revision. Polling/cancellation does
  not serialize the full metadata or hash the unchanged transcript repeatedly.
- Storage failures return safe typed JSON (507 storage_full / 503 database_unavailable).
  Non-JSON HTTP errors never enter model-output validation. Successful current GETs
  clear only read errors; late responses cannot replace a newer result/error.
- Existing 900s/120s and concurrency settings remain unchanged. Stage elapsed time
  still includes local preparation/queue/repair; timeoutPhase distinguishes this
  from actual provider intervals. A timeout or cancel never releases a live gate.
- Small bounded reader-diagnostics/<batch>.jsonl logs contain only IDs, status,
  stage/request/cleanup/gate timestamps, whitelisted transport details and token
  counts, never prompts, source, response text, arbitrary exceptions or credentials.
  A late old batch can audit its own lifecycle but cannot overwrite a new batch's
  results. Failure to write a log cannot turn into a new request.
- Final task diagnostics retain transport exit and gate release even after the
  visible timeout. Failed checkpoints stop follow-up scheduling; existing atomic
  snapshots are retained. Dependencies that did not run say requestSent=false.

Offline coverage: large synthetic live/history repeated reads, explicit saves,
equal-length/in-place source publication, deletion/state/attempt changes while
queued, revoke/reapprove, HTTP/JSON errors, refresh error ordering, timeout/cancel
with non-cooperative providers, late isolation, 429 and citations. Runtime browser
and real provider latency/quality remain unverified for this candidate.
