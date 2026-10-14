# R12 analysis reader workbench — independent frontend candidate

Base: ddeddd491cf08fa2332418c039a336c199ee50d3.
Branch: codex/r12-ai-reader-20261014. Not merged, packaged, installed, uploaded or published.

## Implemented scope

- Reading/side-by-side modes share the same mounted media element and AnalysisPanel.
- The answer uses the remaining workbench height instead of the Fluent 250px cap.
- Pointer and keyboard separators resize the source share, bounded to 24–60%.
- Hiding media keeps its element and playback position. Citation selection reveals the source, clears its filter, seeks the existing validated time and focuses its cue.
- One-click roles keep the existing preview, consent/digest binding, request ID and send lock.
- Template/settings/prompt and raw model draft controls remain accessible in a compact disclosure.
- Existing completed points, verified partials and local revalidation share a small safe Markdown subset: headings, lists, emphasis, code and pipe tables. Unsupported syntax remains text. Raw HTML and images do not become DOM content; links allow only HTTP(S) without embedded credentials. There is no chart inference.
- A provisional delta only marks receipt of an output fragment. It remains an unverified raw draft; it cannot become a formal conclusion. Completed notices with no saved result are described as result retrieval.
- Loading a saved answer starts at its beginning. New updates respect a reader who scrolled away; an explicit button restores following.

No backend, credential, upload-consent, ASR gate, provider or deployment changes. No new dependency.

## Validation actually performed

25 frontend Node tests pass, including real React server-render security checks and existing consent/stream/recovery tests. Production Vite build passes.
User Chrome, synthetic loopback-only UI/API:
- 1774×1232: 809px answer viewport, 16px answer text.
- Actual pointer drag changed the source share from 32% to 40%.
- Citation focused source-cue-2 and sought 10s. Hiding media and changing modes retained playback position (10.124s to 12.158s).
- View switches and expanding old answers left mock submissions, previews, turn reads and bootstrap sessions unchanged.
- A one-click role double-click produced one preview and one mock submission.
- A JSON fragment was explicitly unverified and the current answer had zero formal content nodes.
- Completion preserved the reader scroll offset exactly at 739.333px and offered “回到最新内容”.
- Mock cancellation showed cancelled, not completed.
- Natural 1707×908 viewport: answer height485px, visible list markers. The initial1280×800 override did not apply; a later dedicated run verified actual1280×800.

Only the QA Vite1421 and synthetic API9913 were started. Fixture code has no provider, real key, database, ASR or LLM. Screenshots and detailed evidence are outside the source checkout in ../reader-evidence/. Native WebView, genuine model latency and complete ASR-running layout are not verified.

### Short-window follow-up

A real640×400 CSS viewport exposed a28px answer region and a compare-mode send button clipped by the fixed-height main container. At heights≤560px the workbench now grows as a normal document, with a240px minimum answer viewport, a bounded source viewport and controls following the answer in document flow. The narrow compare grid uses intrinsic row sizes. The synthetic banner supplies an inherited top-offset variable instead of overriding heights after responsive styles.

Only the affected sizes and fold/restore paths were repeated in user Chrome:
- 640×400:240px answer in reading and compare,200px source; page scrolling reaches send and a DOM hit test resolves to the actual button. Expanded advanced controls keep the answer at240px. No horizontal document overflow.
- 1280×800:379.6875px answer,16px body text, no document overflow; send remains visible. Media and source restoration retain analysis478px/source200px.
- 1774×1232:808.8959px answer,16px body text, no document overflow; send remains visible. Media and source restoration retain analysis786px/source200px.
- 640×400 fold/restore retains analysis198px/source200px. These are CSS viewport tests, not a claim of actual200% browser zoom.

The production build passes (54 modules,256ms). No dependency, backend, real request, package or deployment change. Actual200% zoom remains unverified because browser shortcuts did not change zoom and the available control surface has no browser-chrome/native-window zoom control. Native WebView remains unverified because there is no existing synthetic native-instance handshake or controllable native window; no production candidate was launched.

## Follow-on contract proposal: NOT implemented or connected by this change

The newly requested incremental ASR → 1000-character opening judgment → full analysis and correction workflow needs agreement with the independent backend branch. The frontend must never implement its own threshold-triggering model submission.

Suggested read-only job fields (names must be agreed before integration):
- transcript.revision, transcript.source_digest, transcript.stable_char_count, transcript.is_complete; segments contain only stable original chunks and their engine/aligned timestamps. Provisional ASR text is separately labelled and excluded from the threshold.
- analysis_pipeline.version, enabled, state, blocked_reason, opening_generation_id, full_generation_id. Backend owns once-only/idempotent triggering, consent/fingerprint binding, cancellation and restarts. Unknown/missing fields mean “automatic analysis not enabled”, not success.
- Generation analysis_phase = opening/full/manual, source_revision/digest, covered_segment_ids or covered_char_count, supersedes_generation_id. Opening is visibly partial; full can revise it while preserving its history. Completed requires a validated saved result, not a JSON delta.
- Corrections are an overlay: id, segment_id, start/end offsets with an explicit offset unit, original, replacement, reason, source evidence, suggested/accepted/rejected state and revision. The raw transcript remains immutable and independently readable/exportable.
- A correction display can read “罗马生菜［原文：罗马生态］”, with the bracketed original in blue. Reject/restore needs a revision-checked decision endpoint; it must not mutate original ASR text. Unsubstantiated people/numbers remain suggestions, not automatic facts.

Once these fields and lifecycle semantics are fixed, add pure presentation/adapter tests with synthetic data, then jointly validate frontend/backend. This commit does not claim automatic opening analysis, full workflow, correction decisions or end-to-end success.
