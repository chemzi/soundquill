## 1. Implementation

- [x] 1.1 Fix home and processing sidebar layout and keyboard focus, implement native drag-and-drop and current-attempt stage presentation, and update Chromium regressions and screenshots.
- [x] 1.2 Stream packet validation with bounded logs and unchanged receipt semantics, and increase SHA-256 read size.
- [x] 1.3 Implement and verify serial ASR sessions, compatible reuse, provider/configuration changes, timeout, cancellation, and shutdown with owned exit proof.

## 2. Release evidence

- [x] 2.1 Pass full Python and Node suites, Rust desktop file tests, Vite build, OpenSpec validation and independent review. Verify and inspect Chromium screenshots.
- [x] 2.2 Record an isolated preprocessing and worker reuse measurement. Record limits of available real CUDA and desktop verification.
- [x] 2.3 Commit locally, rebuild the frozen backend and 1.3.4 installer, run frozen smoke and compare 7-Zip extracted payloads. Record candidate provenance.

## Verification evidence

- Actual Chromium production-build checks verified 1180 px home and processing widths, reading-drawer keyboard and focus behavior, and its own stage polling. All seven screenshots were inspected. HTML5 drops and the Rust native intake boundary were verified. An Explorer-to-WebView2 drag remains unverified.
- The two-scan synthetic 262:29 packet benchmark produced matching summaries. Median time was 33.783 s before and 23.107 s after. Packet logs fell from 87,740,796 to 218 bytes. The 503,979,314-byte WAV retained the same SHA-256. Larger reads did not measurably improve its hash time in this run.
- Five Windows lifecycle integration tests verified reuse, replacement, idle expiry, cancellation, and shutdown, including zero active processes in the exited scopes.
- Two isolated native imports of the same synthetic speech sample completed with real Nano CUDA using one PID and one model load. Cold and warm end-to-end times were 67.55 s and 10.74 s. Both yielded the same text with punctuation and the same timed token count. The warm attempt omitted imports and model loading. Shutdown verified zero processes in its scope.
- Independent review covered Standards and Spec, including the final task-entry random state isolation. P0 and P1 findings remaining were both zero.
- Python recorded 965 passes and one skip, Node 243 passes and one skip, and Rust `desktop_files` five passes and one ignored test. Each suite reported zero failures. Vite and OpenSpec strict validation passed.
- Frozen smoke verified a relocated backend and its eight frontend files, isolated data, synthetic text import, reader output and shutdown. 7-Zip tested the installer and extracted the matching frozen backend, 98 internal files and 461 notice files. The build root's `installer-verification.json` records the installer and exact source commit.
