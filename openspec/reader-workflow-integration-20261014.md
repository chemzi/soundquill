# Reader / analysis workflow integration candidate

## 2026-10-16: durable verified fragments after interruption

Automatic opening/full analysis now reuses the existing AnalysisPlan checkpoint: each source-validated map is saved before the next cancellable callback/provider request. Phase partial_result retains complete:false, verified_reports and actual completed/total source chunk counts; its phase, generation, attempt and source revision must match the active phase before rendering. Checkpoint events contain counts only; the authoritative GET carries the saved fragments. The existing 32MiB aggregate partial protection still applies.

Failed, cancelled and restart-interrupted phases retain already saved verified fragments, never the unverified draft attached to an exception. Superseded sources and an opening displaced by full analysis clear the old partial. Completion clears partial_result and still requires the existing complete-source validation. No reserved phase is replayed and a failed full analysis cannot launch correction. The reader labels fragments as incomplete and distinguishes reference matching from claim accuracy. This repair is not a real-provider quality/latency or browser/native acceptance result.

Baseline: delivered backend b547f95, frontend9d34d91 and a8a510c. Independent branch: `codex/r12-reader-integration-20261014`. No native package, production deployment, real provider, GPU inference or local browser/headless operation.

## API and UI ownership

- `transcript-progress` is a complete persisted-chunk snapshot. Only matching job/attempt, stable=true and a revision are displayed. Each revision replaces the array; the frontend neither appends duplicated chunks nor computes an analysis threshold.
- An explicit user checkbox authorizes this task's opening/full text to the current configured destination; corrections are separately optional and off by default. Destination fingerprint is re-read before arming. Import/ASR start uses one request ID and preserves the created task if analysis arming fails. Existing global setup consent still applies.
- `analysis-workflow` GET is authoritative. Scoped NDJSON events are wake-ups and actual stage progress. Identity includes job/workflow/attempt/generation and monotonic seq. Generation changes reconnect from the last accepted sequence; replayed deltas never append twice to a saved draft. Callback notifications coalesce for80ms; discard/full-priority notifications clear immediately.
- Saved opening results remain labelled incomplete. Full reservation removes the opening view, including late opening output. A formal answer requires saved completed result/scope flags; EOF, raw JSON, a notice or an aborted stream cannot manufacture completion. Stopping automatic analysis uses only its dedicated endpoint and does not stop/change ASR.
- Failed/interrupted workflow phases never auto-resubmit. Only explicitly authorized binding of uncalled phases is offered when backend states allow it. Already reserved phases are not retried. Manual question/role flows retain their existing preview/digest binding and stored history; a new failed turn does not delete a previous answer.
- Correction GET/decision stays source-digest/attempt-bound. Unicode ranges are interpreted by the backend; the renderer uses returned parts only when segment ID and original text match. Acceptance modifies a separate view, with blue `［原文：…］`; rejection/revocation restores it. Raw transcript, timestamps, source exports and citations are unchanged. All strings render as text or the existing safe Markdown subset.

## Independent subtitle / text input

`POST /api/jobs/import-transcript` accepts `{format:"srt"|"plain",text,name}` through the existing authenticated local API.

- Standard indexed SRT cues require complete time rows and text; malformed/truncated blocks are rejected. Cues retain supplied times, including ordered overlaps. No audio is extracted and no worker, GPU lock or ASR attempt is created.
- Plain text retains original text/Unicode and nonempty line sources. Times are null and `source_type=plain-import` explicitly marks untimed sources. The analysis source validator permits null times only for this imported-source type; timed ASR validation is unchanged. UI citations target the original segment instead of showing fabricated0:00. SRT export is unavailable for untimed text.
- The original UTF8 input is stored independently with SHA256 and immutable transcript/export files. Each import gets a new job ID; equal filenames cannot reuse another source's answer. Complete source snapshot digests bind analysis and corrections.
- The limit is2,000,000 Unicode code points /16MiB; overflow is rejected, not truncated. Reader preview is initially600 cues, with expand/search/citation access to the rest. This UI bound is never used by the analysis planner or workflow API.
- A configured engine is required by ASR actions, not by authenticated text reading/analysis. Bootstrap still performs local health/desktop-instance checks plus the same Origin/capability flow. API credentials and ASR gate/lifecycle logic are unchanged.

## Terminal validation performed

- 33 frontend Node checks pass, including the actual delivered workflow HTTP routes behind a synthetic capability, the shared frontend client and React source/result renderers. The child fixture starts on an ephemeral loopback port and exits normally. It never instantiates a real provider or ASR.
- 59 related Python checks pass: imported sources, delivered workflows, safe drafts, complete-source analysis and existing manual analysis.
- HTTP sequence:999 stable characters cause zero calls;1000 plus sentence boundary causes one opening. Provisional JSON stays a draft; full priority supersedes opening. Full/correction requests execute once. The accepted astral-prefix correction uses Unicode offset1 and can be reverted; original source remains identical. Cancellation prevents a subsequent full phase.
-601 synthetic SRT cues reach provider input, including `seg000601` and its exact1200s source time. Included/total coverage is601/601. Plain source citations keep null times. Missing ASR configuration and a pre-existing gate do not cause extraction/ASR. A failed manual retry retains the preceding complete document and history.
- Closed NDJSON without a saved result remains running, not completed. Foreign identities, duplicate seq and late opening generations are rejected. Source-bound raw HTML and correction strings stay inert.
- Production build:61 modules,392ms. `git diff --check` passes. Protected ASR/media/process files, native source and dependency manifests retain Git contents relative to b547f95.

Tests use existing Node/Python dependencies. Set `SOUNDQUILL_TEST_PYTHON` to an existing API Python and `PYTHONPATH` to the existing runtime dependency directory when running `tests/workflow-integration.test.mjs`; no install is required. Python regression profiles must be isolated via `SOUNDQUILL_APP_HOME` and `SOUNDQUILL_DATA_DIR`.

## Still unverified / handoff

New React interactions and layouts need parent-coordinated remote browser QA. The previously verified small-height reader layout is retained in source, but old screenshots are not evidence for these new controls. Actual200% browser zoom and native WebView remain unverified. The old `reader-fixture.mjs` is a reading-only fixture and does not provide the new workflow/import API; remote integration QA must use an isolated synthetic backend that implements the new routes. Terminal SSR/API tests are not browser or native acceptance.

Real API latency, actual ASR text quality, model comparisons and live provider failure behavior have not been measured. Nano remains20-second durable-chunk input, not native token streaming. No media/ASR precision, VAD, overlap, model weights or safety threshold change. No website/Bilibili grabbing, comments, advertisements or reference-code import.
