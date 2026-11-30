## 1. Worker and ownership

- [x] 1.1 Verify Nano dtype and tensor input through the normal worker entry and cover SenseVoice, tensor fallback and memory admission.
- [x] 1.2 Verify disjoint scheduling, checkpoint replay, secondary failure recovery, merged progress, and Windows cancellation and session retirement.

## 2. Verification and local delivery

- [x] 2.1 Compare cold FP32 and new single-worker inference on the same four-chunk isolated synthetic speech on the RTX 3070 Ti. Record allocator peaks, wall and inference times, text and timestamp comparisons, the automatic dual admission and overlap if admitted, source hashes and process exit proof.
- [x] 2.2 Run full Python and Node, Rust desktop file tests, production Vite and Chromium. Inspect all seven 1180×790 screenshots and obtain independent implementation review.
- [x] 2.3 Commit locally on the authorized branch and rebuild from that revision. Verify the frozen backend on isolated data, run 7-Zip test and extraction, and update the local installer evidence.

## Verification evidence

- The independent implementation review found and rechecked final progress publication, secondary timeout monitoring and the remaining primary growth allowance at secondary load. No P0/P1 or remaining review findings were reported.
- The RTX 3070 Ti result on four 20-second synthetic segments matched FP32 text and all 200 token timestamps. BF16 Tensor used 2357.59/2416 MiB peak allocated/reserved versus 3495.08/3628 MiB in FP32. The first automatic trial exposed dedicated-memory contention, timed out in the secondary and recovered all four chunks. With the dedicated-memory correction, the measured allowance was 2219 MiB and automatic scheduling stayed single. Both trials verified zero owned processes after shutdown. Real dual overlap and acceleration remain unmeasured with the corrected admission gate.
- Full Python reported 979 passed and one skipped. Node reported 243 passed and one skipped. Rust desktop files reported five passed and one ignored. The production Vite build and 15 Chromium checks passed with no page or console failures. All seven 1180×790 screenshots were inspected.
- The isolated relocated frozen smoke passed and exited normally. The candidate passed 7-Zip test and extraction, with the desktop executable, backend, 99 internal files, eight frontend files and 461 notice files cross-checked. The build directory's installer verification records the shipping revision, screenshot paths and artifact digest.
