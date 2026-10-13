# ASR execution-before-ownership boundary and durable release

This isolated source candidate supersedes the snapshot-only cancellation
limitation in `asr-cancel-observation-20261013.md` for newly created Windows ASR
attempts. Existing unknown attempts and historical diagnostics remain intact.
It has not been packaged, installed or deployed.

## Owned execution scope

Create the original launcher with CREATE_SUSPENDED and keep the original
process and primary-thread handles. Before any user code executes, assign it
to a fresh anonymous Windows Job and query membership/default limits. Neither
BREAKAWAY nor SILENT_BREAKAWAY nor KILL_ON_JOB_CLOSE is enabled; the Job handle
is not inherited. The only accepted caller flag is CREATE_NO_WINDOW (or zero).
Restore the external DLL search boundary, bind the launcher's creation identity
and commit attempt ownership/pending state before ResumeThread. Accept exactly
one previous suspend count; uncertain return values are never retried.

The proof covers ordinary CreateProcess descendants, including nested Python
launchers and descendants whose intermediate parent exits before a snapshot.
It does not claim control of WMI, services or other external process brokers.
Snapshots remain supplemental identity evidence. A missing snapshot edge does
not undermine a kernel Job boundary, but inconsistent entry identities and
retained-handle query failures block release. The worker/checkpoint/media
integrity source bytes, interpreter arguments and ASR environment are unchanged.

## Cancellation and final publication

Keep the existing attempt cancellation lease and the existing taskkill path.
No TerminateProcess, TerminateJobObject, kill-on-close, privilege/security
change, discovered-PID termination or fallback terminate/kill is introduced.
Taskkill return 0 does not prove exit; refusal is recorded and cannot authorize
another termination route. Cooperative exit can still supply a real proof.

Release requires the same attempt and root creation identity, all retained
matching process handles signaled, no unresolved authoritative query errors,
and assigned-before-resume Job ActiveProcesses==0 with forbidden limits absent.
Root exit with a live grandchild cannot release or close the last Job handle.
Normal finalization first waits read-only for at most two seconds because the
launcher can exit before child interpreter teardown. If the Job drains within
that bound, publish only after the full proof. If it does not, request the
existing stop and retain a failed result; a subsequently proved stop may release
the gate but cannot turn that stopped task into completed. Its error must
describe the actual confirmed/unconfirmed gate state.
Each new attempt clears the earlier attempt's normal-finish message. A complete
exit proof with an incomplete durable commit is reported as an exit-confirmed
commit failure, not as unknown process membership; its gate remains blocked.
If Assign fails, an empty Job alone proves nothing: the finite no-user-code
abort exception also requires actual suspended creation, ResumeThread never
attempted, and the matching retained root handle signaled. Resume requested but
unconfirmed is excluded from that exception.

Write an immutable per-attempt exit proof; commit its digest and release only
that attempt's guard with a conditional SQLite update; mark the retained audit
as verified; then remove only the matching memory owner and close handles.
Any write failure retains pending state and ownership. Pending audit records
can be repaired after restart only from an already-committed matching proof
digest, including an outer failure save reasserting that same guard. This replay
never queries guessed old PIDs or changes a different current attempt's guard.
Malformed, old unknown and unrelated audit markers cannot be replaced or
deleted to unlock the application. save/release serialize through the gate
lock so polling cannot overwrite the committed proof mapping.

## User behavior and limits

A proved cancellation returns cancelled and permits another task, unless
another unresolved attempt still blocks the global gate. Completed transcript
and TXT/JSON/SRT/VTT remain readable. Timeout/other failure may remain failed
while releasing a fully proved process scope. Unknown membership, active
members, unreadable retained handles or incomplete durable release keep failed
and block new ASR/resume; checkpoints and evidence remain.

The immutable proof preserves the first adjudicated cancellation outcome.
Watchdog/timeout cleanup explicitly records a non-cancellation outcome even
if a cancellation event arrives later. Audit retry and startup reconciliation
cannot turn that timeout failure into cancelled.

Anonymous Job ownership lost before a complete proof cannot be reconstructed
after a backend crash. Neither restart alone nor deleting a marker is a
supported recovery. No automatic migration of old snapshot-only gates is
claimed. A live retained owner can finish an incomplete audit after its proof
is committed; startup can replay such committed proof/audit work. Existing
unknown historical gates still require an independently verified lifecycle
and a separately designed recovery procedure; this candidate does not invent
one from old PIDs.

## Evidence and acceptance scope

The same existing ASR interpreter's stdlib preflight confirms suspended entry,
Job assignment, root exit while descendants remain active and natural group
zero with no termination calls. A first pre-create query buffer-size failure
(error 24) remains in evidence; ctypes structures and returned-size checks fix
that implementation error.

Finite real acceptance uses only the existing public nominal42s complete
three-chunk cache. Cancel then create a distinct task through the actual upload
endpoint, seeding only that same public complete cache before execution; require
cancelled then completed, both Job scopes zero, original source/PCM/receipt/
chunk hashes unchanged, no new model inference, no LLM and no fallback. This is
a cached lifecycle acceptance, not fresh inference throughput or installer QA.
Independent QA must execute against a fixed clean commit before rollout is
considered. Synthetic tests cover tool-success/live-members, retained query
failure, assign/resume/DLL failures, wrong attempts and partial durable writes.
