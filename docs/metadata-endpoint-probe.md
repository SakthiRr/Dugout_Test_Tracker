# Metadata Endpoint Probe V2

The workflow now adds a direct District movie-page investigation to the existing SeatFinder diagnostics. It is evidence-only and does not feed tracker calculations.

## District discovery method

1. Read District movie slug and content ID from the normal discovery JSON.
2. Fetch the District movie page and parse its server-rendered __NEXT_DATA__ JSON.
3. Enumerate every fmtGrpId and the language label attached to that group.
4. Fetch the movie page once per group using ?frmtid=<fmtGrpId>.
5. Extract session-shaped records and preserve raw fields: lang, tags, scrnFmt, audi, subtitle, premiumLabel and fmtGrpId.
6. Save the page HTML, initial Next.js JSON and every group JSON response in the artifact.

This follows the group-discovery pattern in https://github.com/itsmessk/district-ticket-tracker.

## Evidence rules

- fmtGrpId is a group identifier, not a language.
- Use explicit group language labels and session lang only.
- Do not infer language from tags: they can be generic filters.
- Keep projection, auditorium, subtitle and premium labels separate.
- HTTP block, missing __NEXT_DATA__, empty group list and empty session language are distinct outcomes.
- Raw responses are retained for review.
- This probe does not alter show counts, gross, tickets, occupancy or deduplication.

## Run

GitHub Actions -> Metadata Endpoint Probe -> Run workflow. The artifact is dugout-metadata-endpoint-probe and includes district_language_group_probe_v2.json and raw District group JSON.


## Standalone District probe V3

The workflow now accepts a direct District movie-page URL and runs the District language/format-group probe independently of the SeatFinder/BMS collection step. The probe does not use WARP and saves the initial page HTML, parsed Next.js JSON, and one raw JSON response per discovered `fmtGrpId`. It requests the selected collection date with each group. This allows District evidence to be collected even if BMS returns HTTP 403 or WARP cannot establish a tunnel. The default URL is Avengers: Doomsday in Chennai; replace it with the movie's District page URL for another title/city.
