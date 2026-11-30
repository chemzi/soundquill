## ADDED Requirements

### Requirement: Serial offline ASR session

The backend SHALL run serial attempt-bound requests in a single offline session and reuse the loaded model only when the selected runtime and model identity match. It SHALL preserve the one-shot worker interface and checkpoint integrity.

#### Scenario: Compatible and incompatible tasks

- **WHEN** two successful tasks run sequentially against the same engine before idle timeout
- **THEN** the second task SHALL report model reuse and omit imports and model loading
- **WHEN** the provider, runtime configuration or model changes
- **THEN** the previous worker SHALL retire before inference on the new configuration

### Requirement: Verified ownership and bounded lifetime

Windows SHALL assign persistent workers to their own JobScope before user code. Cancellation SHALL enforce the existing attempt lease and complete owned exit proof. An idle worker SHALL exit after 300 seconds by default, configurable for tests. Backend shutdown SHALL retire idle and active workers.

#### Scenario: Cancellation and next request

- **WHEN** the user cancels a running ASR attempt
- **THEN** the worker SHALL be discarded and the cancellation state SHALL require the existing exit evidence
- **AND** a later user-initiated task SHALL use a fresh worker after the gate clears

### Requirement: Current-attempt stage feedback

The API SHALL expose recognized current-attempt worker stages while transcribing, and the UI SHALL present clear localized initialization, model loading and inference messages.

#### Scenario: Cold launch

- **WHEN** the worker is fingerprinting, importing or loading the model
- **THEN** the processing view SHALL show the corresponding phase for this attempt
