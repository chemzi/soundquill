# SoundQuill implementation decisions — v0.1.0

Original HearAI product/architecture/requirements/acceptance remain Draft in `openspec/`; only the project name changed. This implementation does not replace the original architecture or redefine long-media acceptance.

## Vertical slice

React/Tailwind → loopback FastAPI → ffprobe/ffmpeg → isolated FunASR GPU worker → Transcript Store → SQLite history → TXT/JSON/SRT/VTT exports. Tauri 2 wraps the same React frontend. The current desktop shell requires the separately started local API; bundling and lifecycle integration remain an explicit next phase.

Nano is the prototype's timed-subtitle provider because its existing local implementation returned final-text token timestamps during Phase0. This is not a final default-model decision. SenseVoice is explicitly text-only when its output lacks timing. Whisper compatibility and Ollama/Qwen summaries are unimplemented. Error, cancellation, invalid alignment, and empty transcript stop export publication; no summary is invoked.

## Timing provenance

Nano's `timestamps` supply token/start_time/end_time/score in seconds. We retain these in `words`/`timestamps`, record source `nano-native-ctc-forced-alignment`, and group observed tokens into cues with first/last observed boundaries. No uniform character distribution, guessed sentence duration, or whole-file artificial cue is used. Tokens must match final text and be ordered/in range. Low-score tokens remain visible in JSON; scores are not calibrated transcript confidence. `confidence` is null rather than an invented aggregate.

20-second audio chunks limit one inference request; offsets are exact positions in extracted PCM. This basic non-overlapping slicing has not been accepted for long audio and can cut a word. Long-media work must add validated VAD/boundary handling and examine omissions/duplicates before claiming Phase1 completion.

## Runtime isolation

API dependencies are pinned into project `.runtime/site-packages`, with all transitive versions recorded in `requirements-api.lock`. The existing verified ASR interpreter is supplied only by ignored `.local-runtime.json`; its packages are not changed, and API PYTHONPATH is removed from the ASR subprocess. ASR network sockets, package installs and hub update checks are disabled. Model paths must already exist. Models, media, private paths and logs are ignored by Git.

The local cache's exact model revision is not established: metadata says `local-cache-revision-unverified`, with configuration/adapter hashes for traceability. We do not label it as the current hub revision. Cache revision/weight digests are a remaining reproducibility gap.

## Failure handling and scope

Each task has a project directory and persisted SQLite metadata. GPU execution is serialized. Cancellation terminates the owned ASR worker/ffmpeg process and prevents successful export responses. Individual extraction/ASR operations have a 300-second timeout. This timeout is a prototype safety bound, not the original 30-minute performance acceptance.

Source media remains locally retained for playback; data cleanup/retention settings and packaging are not implemented. Single upload limit is 2GiB. UI reports real phases and completed/total chunks, without estimated percentages. Native media time is the sole playback clock; cue clicks seek that player.

Current backend is loopback-bound with an explicit origin allowlist. Authentication tokens, multi-user/network deployment and public service are not part of this local MVP. Do not bind it to 0.0.0.0.
