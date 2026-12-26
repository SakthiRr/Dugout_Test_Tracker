# Metadata Endpoint Probe

## Purpose

A separate, evidence-only workflow for investigating metadata that the current showtime/seat-map collector misses. It does not change tracker calculations or promote candidate fields automatically.

## What it checks

- BMS event/show response candidates for language, subtitle language, format/experience, screen and session attributes.
- District raw response candidates for language tags, subtitle, screen format, premium label, auditorium, and language/format-group identifiers such as `languageFormatGroups`, `fmtGrpId` and `frmtid`.
- Whether each candidate is absent, present but empty, populated in some records, or populated throughout the captured sample.
- Raw JSON paths and bounded examples so candidate values can be reviewed before normalization.

## Important limitation

The current SeatFinder collection path may only return the District group selected by its own discovery logic. This probe inventories group identifiers if they appear in captured diagnostics; it does **not yet guarantee enumeration of every District language/format group**. A follow-up implementation must parse the movie page's server-rendered group list and fetch every group independently, then reconcile the resulting session IDs. Do not interpret a single-group result as complete language coverage.

Similarly, BMS fields appearing in the raw response do not prove they apply to every show. Event-level and session-level values must be distinguished.

## Run

GitHub Actions → **Metadata Endpoint Probe** → Run workflow. Choose movie, city, date and platform. The artifact is named `dugout-metadata-endpoint-probe`.

## Evidence rules

- Preserve raw field names and values.
- Empty, absent, ambiguous and blocked are different outcomes.
- Never infer language from an opaque ID, auditorium name, subtitle text that resembles audio technology, or a generic format label.
- Do not feed this report into tracked gross, tickets sold, occupancy or deduplication.
