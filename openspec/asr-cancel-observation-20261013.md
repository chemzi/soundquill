# ASR cancellation observation: safety subset

Status: source candidate only; complete Windows process-tree cancellation is NOT validated. No installer or deployment in this change.

## Decision and ownership

Existing cancellation lease is retained. The Windows ASR path may use only its existing taskkill /PID /T /F mechanism against the still-live identity-bound Popen launcher. It does not invoke terminate/kill or request PROCESS_TERMINATE after denial. The observer opens only QUERY_LIMITED_INFORMATION|SYNCHRONIZE, verifies retained creation identities/parent relationships, and waits on retained handles with a bounded shared deadline.

CLI status, observed process exit, and complete descendant coverage are different facts. Snapshots are best effort: short-lived intermediate processes and Python startup hooks precede the handshake. Consequently tree_complete is false in this source candidate. All observed objects exiting is reported accurately but remains failed/unconfirmed, never cancelled. This intentionally prevents an unsupported success claim; it is not a completed lifecycle solution.

## Failure and concurrency

Before ASR spawn, SQLite must commit asr_exit_guard_pending. Stop intent and retained ownership precede fallible lease/marker writes. Marker-write failure leaves the memory owner and SQLite pre-spawn guard; unreadable durable ownership fails closed. Startup restores the guard without reopening or terminating historical PIDs. A pending row is exempt only for a current active, retained observer; mere membership in jobs is insufficient.

An unconfirmed cleanup blocks same-job resume and all new ASR globally. The guard has no automatic or user clearing endpoint. A cancellation after ASR starts therefore leaves this candidate persistently locked, including after restart; it is unsuitable for ordinary production rollout. Cancelling before an ASR process starts can still return cancelled. Full scope proof and a reviewed recovery/lifecycle mechanism remain required before production rollout; deleting markers or ignoring denial is not a supported recovery. New uploads are rejected while blocked. Existing completed transcripts and their exports remain readable. Successful normal ASR remains available when no unconfirmed guard exists and every observed identity-bound process has exited.

Observer/GPU ownership is retained through raw parsing, normalization and the terminal publication lock. Normal finalization checks all observed objects before publishing or closing handles; a live worker or unavailable identity fails and retains the gate. This observed-set check does not establish arbitrary tree coverage or authorize a cancelled result. Late cancellation cannot become cancelled after observer closure. Shutdown registers active owners under the same job locks before per-object lease writes, so a historical write error cannot skip other owners. Unexpected observer creation/processing errors preserve the pending guard and actual Popen reference. Worker/checkpoint/integrity source bytes and the ASR interpreter environment are unchanged.

## Diagnostics and evidence

Per-attempt cancel-process-events.jsonl stores relative monotonic times, fixed event/error labels, tool exit code and allowlisted safe output, PID/creation identity and exit states. Unknown stdout/stderr and exception text are redacted; argv, configuration, private media and transcript are not recorded. Timeout remains timeout; a failed recovery does not report the parent stopped unless observed.

Tests distinguish mocked API contracts from real self-expiring controlled processes and existing public nominal-42-second cached ASR. They do not prove arbitrary tree completeness or recognition accuracy. No long transcription, real LLM, private media, elevation, security changes or installation is authorized by this change.
