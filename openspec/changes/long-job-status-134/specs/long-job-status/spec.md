## ADDED Requirements

### Requirement: Compact status responses preserve full transcription

The local service SHALL return up to 50 recent job records without transcripts and shall omit only the three word timing arrays from the transcript in job detail. It SHALL preserve original stored metadata and native timing in internal readers and exports.

#### Scenario: Open a legacy long job

- **WHEN** the service opens a SQLite database containing a completed 4.4-hour transcription in the existing format
- **THEN** the history response contains only job metadata and the detail response includes the full segment text and segment timing without the three word timing arrays
- **AND** the source remains available through the reader, native sentence subtitles and original exports with no transcript rewrite

#### Scenario: Open a completed history entry or watch transcription complete

- **WHEN** the user opens a completed history entry or a running task reaches completion
- **THEN** the client renders the reader from completed job details and uses a 15-second timeout for its primary status request
