## ADDED Requirements

### Requirement: Nano GPU precision and audio input

Nano SHALL initialize and generate with BF16 LLM weights on supported CUDA and FP16 on other supported CUDA devices. Fresh Nano admission SHALL require at least 2200 MiB. The audio pipeline SHALL keep its existing FP32 precision and accept the prepared audio as a contiguous mono float32 in-memory tensor with WAV compatibility fallback.

#### Scenario: CUDA supports BF16

- **WHEN** a Nano task starts on a compatible CUDA device
- **THEN** initialization and generation use BF16 for the LLM without setting audio precision flags, and the engine records the actual dtype and whether direct tensor input was used.

### Requirement: Memory gated Nano concurrency

The owned Windows Nano session SHALL use at most two workers and SHALL admit a secondary only when four or more chunks are pending, `SOUNDQUILL_ASR_MAX_WORKERS` allows two (default 2), and at least 2800 MiB of measured GPU memory remains for the secondary after primary growth allowance. Both workers SHALL share the attempt lease and checkpoint signature with disjoint assignments. The backend SHALL publish merged progress for job status and the incremental reader. Text and the final result SHALL remain in source order.

#### Scenario: The secondary fails after writing a checkpoint

- **WHEN** the secondary fails during startup or inference
- **THEN** its exit is confirmed, valid checkpoints are retained, and the primary processes only missing chunks and publishes observed worker metadata.

#### Scenario: The user cancels during a split

- **WHEN** the user cancels a task with two active workers
- **THEN** the owned scope is stopped and observed empty before cancellation is confirmed and the admission gate is released.

#### Scenario: The owned session is retired

- **WHEN** the idle lifetime ends, the provider changes, or the backend shuts down
- **THEN** all owned workers are retired and their process exit is confirmed.
