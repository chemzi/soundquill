# SoundQuill implementation decisions — v0.1.0

Original HearAI product/architecture/requirements/acceptance remain Draft in `openspec/`; only the project name changed. This implementation does not replace the original architecture or redefine long-media acceptance.

## Vertical slice

React/Tailwind → loopback FastAPI → ffprobe/ffmpeg → isolated FunASR GPU worker → Transcript Store → SQLite history → TXT/JSON/SRT/VTT exports. Tauri 2 wraps the same React frontend. The current desktop shell requires the separately started local API; bundling and lifecycle integration remain an explicit next phase.

Nano is the prototype's timed-subtitle provider because its existing local implementation returned final-text token timestamps during Phase0. This is not a final default-model decision. SenseVoice is explicitly text-only when its output lacks timing. Whisper compatibility and Ollama/Qwen summaries are unimplemented. Error, cancellation, invalid alignment, and empty transcript stop export publication; no summary is invoked.

## Timing provenance

Nano's existing local implementation applies `torchaudio.functional.forced_align` to its CTC logits and final-text CTC target tokens, using a 0.06-second frame stride. We retain the returned tokens in `tokens`/`timestamps`/`words` (the last is a legacy field, not lexical word segmentation). Provider metadata declares seconds and source `nano-local-ctc-forced-alignment`; other providers cannot inherit Nano provenance. Unverified but explicitly second-based engine times use `engine-returned-timestamps`; absent units disable SRT. Local implementation/configuration hashes are recorded, and its precise hub revision remains unverified. No new aligner or VAD is introduced. Tokens must match final text, remain inside each actual PCM chunk duration, and stay ordered across all outputs/chunks. No sorting, clipping, uniform distribution or estimated sentence duration is applied. Scores are not calibrated transcript confidence.

20-second audio chunks limit one inference request; offsets are exact positions in extracted PCM. This basic non-overlapping slicing has not been accepted for long audio and can cut a word. Long-media work must add validated VAD/boundary handling and examine omissions/duplicates before claiming Phase1 completion.

## Runtime isolation

API dependencies are pinned into project `.runtime/site-packages`, with all transitive versions recorded in `requirements-api.lock`. The existing verified ASR interpreter is supplied only by ignored `.local-runtime.json`; its packages are not changed, and API PYTHONPATH is removed from the ASR subprocess. ASR network sockets, package installs and hub update checks are disabled. Model paths must already exist. Models, media, private paths and logs are ignored by Git.

The local cache's exact model revision is not established: metadata says `local-cache-revision-unverified`, with configuration/adapter hashes for traceability. We do not label it as the current hub revision. Cache revision/weight digests are a remaining reproducibility gap.

## Failure handling and scope

Each task has a project directory and persisted SQLite metadata. GPU execution is serialized. Cancellation terminates the owned ASR worker/ffmpeg process and prevents successful export responses. Individual extraction/ASR operations have a 300-second timeout. This timeout is a prototype safety bound, not the original 30-minute performance acceptance.

Source media remains locally retained for playback; data cleanup/retention settings and packaging are not implemented. Single upload limit is 2GiB. UI reports real phases and completed/total chunks, without estimated percentages. Native media time is the sole playback clock; cue clicks seek that player.

Current backend is loopback-bound with an explicit origin allowlist and TrustedHostMiddleware accepting only localhost/127.0.0.1. Version 0.1.1 additionally creates a cryptographically random in-memory capability on each service startup. Bootstrap requires an allowlisted Origin and explicit custom header. Private APIs require the capability header; only exact GET media/known-export routes also allow a single query capability for HTML media/track loading. Duplicate or conflicting credentials are rejected. Downloads use authenticated fetch and temporary blobs. Capabilities are never intentionally persisted in configuration, SQLite, browser storage, exported metadata or application evidence; Uvicorn access logging is disabled to keep media query values out of its logs. Media query values exist in the local DOM/network and are bearer secrets: this does not defend against local malware, a compromised allowed origin, or XSS. No-referrer/no-store responses reduce leakage. Host validation and credential tests mitigate the reported direct browser-origin boundary, but a complete browser DNS-rebinding attack has not been reproduced. Native Tauri media/bootstrap compatibility is still blocked by unavailable desktop tools. Do not bind to 0.0.0.0.

Probe, extraction and ASR share owned subprocess registration, timeout and cancellation. Pre-cancelled queued tasks skip configuration/probing, and termination waits for child exit before cancellation is published. Shutdown also joins task threads; export publication retains its cancellation lock. Real ffprobe corruption tests use a valid isolated runtime configuration; separate owned-child and two-process restart tests verify process exit, SQLite persistence and startup capability expiry.
