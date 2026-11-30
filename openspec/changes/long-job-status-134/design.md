## Decisions

- Keep every top-level history field except `transcript`. Materialize the SQLite JSON projection at startup for existing rows and maintain it in the same transaction as each insert, update, or delete. Retain the latest 50 rows in the existing order. This keeps request work proportional to the projected rows even when every row holds a long transcript.
- Materialize the historical status detail alongside the history summary using SQLite JSON removal. A cold detail request then reads only the compact row. For live and cached full reads, copy the transcript fields needed by the UI. Full internal lookup and saved file exports continue reading the original data.
- Show a loading state for a completed history selection until its detail is available. The existing completion response supplies the source when a running job completes. Give status requests 15 seconds and clear an earlier timeout when polling recovers.

## Verification

Use isolated legacy-format SQLite data with 2,990 segments and 80,744 timed tokens. Compare status response size and latency, original metadata bytes, reader source, native sentence subtitle times and original export bytes. Verify the browser completion and history selection paths, full suites, and extracted 1.3.4 payload.
