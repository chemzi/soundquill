## Context

The backend serializes ASR under an existing GPU lock. Windows creates ASR suspended, attaches a JobScope before resuming it and uses retained identities and kernel accounting for cancellation proof. Each attempt already writes its own lease, stages, checkpoints and output.

## Goals / Non-Goals

**Goals:** Retain models between compatible tasks, retire workers on cancellation, idle, shutdown and engine changes, and preserve current content-binding and offline behavior.

**Non-Goals:** Model changes, inference tuning, installation, changes to the old runtime, additional providers and network service endpoints.

## Decisions

- The application owns at most one idle worker. A private inherited stdin delivers one command at a time. Only the current attempt's acknowledged successful command can leave a session idle. An attempt keeps its own observation and cancellation guard through final publication. Pool eligibility does not substitute for process exit proof.
- The process starts under existing suspended JobScope ownership. Persistent sessions additionally use kernel kill-on-close for unexpected backend termination. Active cancellation writes the lease and stops the retained Windows JobScope before proving zero remaining processes and releasing the gate. Idle retirement closes the command pipe and stops the owned scope if necessary. If retirement is unconfirmed, new ASR remains blocked.
- Reuse requires matching provider and ASR runtime settings. The worker verifies actual model and reviewed code identity against its loaded model before inference. Fingerprinting and checkpoint signatures keep content hashes, including independent WAV content verification via 4 MiB reads. A detected model identity change retires the old model before executing the new task.
- The cached model restores its post-load random states at the beginning of each warm task, matching the one-shot task boundary. Chunk input, inference cache and output stay local to the attempt.
- Stream ffprobe packet output into the existing continuity validator and retain stderr and compact validation summaries. Process lifecycle and timeout semantics continue to apply.
- The job detail response exposes an allowlisted `asr_stage` string for the current running attempt. The UI consumes it for status labels. Tauri drops pass validated original paths into the existing native import/subtitle path, while Chromium retains HTML5 file input.

## Risks / Trade-offs

- Independently hashing WAV and model content preserves existing checkpoint trust. Measure warm model startup separately from fingerprinting and first inference.
- Synthetic owned-process tests cover lifecycle without allocating GPU memory. Real CUDA testing uses only an isolated public/synthetic sample and proceeds only if it can avoid competing with the existing user's transcription.
