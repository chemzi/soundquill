## ADDED Requirements

### Requirement: Usable collapsed library

Outside reading mode the collapsed layout SHALL leave exactly one full-width workspace column and a visible reopen control. The reader SHALL retain its drawer and keyboard access.

#### Scenario: Home and processing at 1180 pixels

- **WHEN** the library is collapsed on home or processing
- **THEN** the workspace SHALL be 1180 pixels wide and its primary content and reopen button SHALL be visible

### Requirement: Original path intake and streamed packet checks

Tauri SHALL prefer the existing native import flow for dropped local media and retain browser file-drop support. Packet validation SHALL preserve the existing timestamps, count, payload and preparation-signature rules while persisting only summaries or errors.

#### Scenario: Wrap recovery

- **WHEN** wrapped media requires packet verification and playback reconstruction
- **THEN** both packet scans SHALL validate complete packet streams without writing full packet logs
