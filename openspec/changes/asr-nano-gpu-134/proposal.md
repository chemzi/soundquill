## Why

Nano loads its language model in FP32 and round-trips each prepared chunk through a temporary WAV. The existing owned session can reduce memory and I/O and admit a second Nano worker when the actual CUDA budget permits it.

## What Changes

- Set the language model dtype at load and generation, and prefer float32 tensors for Nano audio.
- Schedule up to two disjoint Nano slices, publish merged progress, and resume unfinished secondary slices on the primary after a confirmed secondary exit.
- Rebuild and verify the 1.3.4 local installer and capture isolated RTX 3070 Ti results and seven Chromium screenshots.

## Capabilities

### New Capabilities

- `asr-nano-gpu`: Nano inference precision, tensor input, and conditional concurrency over durable chunks.

### Modified Capabilities

## Impact

ASR worker, session progress, checkpoint publication, owned Windows processes, and frozen worker payload. The existing API, prepared audio, alignment contracts, application identity and provider configuration are retained.

## Review

- Initial review requested explicit Windows nesting and retirement, single-writer progress and checkpoint separation, and measurable CUDA acceptance. These contracts were clarified in the complete artifact set for a fresh review.
- Fresh independent review cleared requirements, feasibility and acceptance. It highlighted the need to verify a retained suspended child's exit if inner assignment fails.
