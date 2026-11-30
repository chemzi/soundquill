## Why

Completed long transcriptions can exceed the desktop status timeout because both status endpoints serialize the original word timing arrays.

## What Changes

- Return a small history list and compact job details on the existing routes.
- Load history details before rendering a completed source and allow 15 seconds for a status request.
- Verify compatibility with legacy SQLite records and rebuild the local 1.3.4 installer.

## Capabilities

### New Capabilities

- `long-job-status`: Bounded desktop status responses for long transcriptions.

### Modified Capabilities

## Impact

Local SQLite history projection, status GET routes, and desktop history selection. Original transcription data and the reader, subtitle, and export contracts are retained. Work order 13 authorizes direct implementation and local packaging on the release branch.
