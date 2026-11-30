## 1. Status and history

- [x] 1.1 Project history and job status data while preserving stored metadata and full internal reads.
- [x] 1.2 Hydrate history selection and verify automatic transition to the reader on completion.

## 2. Verification and local delivery

- [x] 2.1 Measure the legacy long-job regression, including the history list, reader, native subtitles and original exports.
- [x] 2.2 Run full Python and Node, Rust desktop file tests, production Vite and Chromium with eight screenshots. Obtain independent review.
- [x] 2.3 Prepare the reviewed source revision for the reproducible local 1.3.4 build on the release branch.

The local `installer-verification.json` records the candidate revision, relocated frozen smoke, 7-Zip test, and extracted payload comparison. It is published from the clean source revision after packaging.

## Verification evidence

- A legacy fixture with 2,990 segments and 80,744 timed words reduced history from 16.20 MB to 249 bytes and status detail to 736,992 bytes. The 20-job history returned 4,961 bytes. The full metadata, original exports and native sentence boundaries were verified.
- Chromium passed 18 checks. An isolated 4.4-hour history entry opened the visible source and Ask. A separate local 80-second SenseVoice CUDA job entered the reader automatically and exported all four formats. All eight 1180×790 screenshots were inspected.
- Independent review verified projection transactions and rollback. The GET-only change retains full cancellation and recovery responses.
- Python passed 1,005 tests with one skip. Node passed 247 with one skip. Rust desktop files passed five with one ignored. Vite production build and strict OpenSpec validation passed.
