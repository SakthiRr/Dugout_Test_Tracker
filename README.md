# Dugout_Test_Tracker

## Live seat snapshot test

This repository uses the read-only [seatfinder](https://github.com/AyushRajSinghParihar/seatfinder) collector in GitHub Actions to retrieve live showtimes and seat maps from BookMyShow and District.

### Network route

BookMyShow returned HTTP 403 from the ordinary GitHub-hosted runner route. A separate connectivity test proved that Cloudflare WARP can retrieve the BMS Chennai Avengers: Doomsday page (HTTP 200) and its showtimes API (HTTP 200 with JSON data).

The **Live Seat Snapshot** workflow now starts a temporary WARP SOCKS5 proxy and passes it to SeatFinder using `SEATFINDER_PROXY=socks5h://127.0.0.1:1056`. The The default collection queries both BookMyShow and District so the Chennai result is not limited to one provider. You can select either provider individually when diagnosing source-specific failures.

### Run it

1. Open the [Live Seat Snapshot workflow](https://github.com/SakthiRr/Dugout_Test_Tracker/actions/workflows/live-seat-snapshot.yml).
2. Tap **Run workflow**.
3. Default collection: **Avengers: Doomsday · Chennai · all discovered dates · BookMyShow · all matching shows per date**.
4. Start the workflow, then open the completed run.
5. Inspect the job log and download the `dugout-live-seat-snapshot` artifact.

The workflow runs on Python 3.12 and allows up to 6 hours for a full-city collection. WARP is created temporarily for that run and stopped afterward. SeatFinder uses `--all` to request seat maps for every matching show returned by its showtime discovery, requests full seat-map detail, and does not book or hold seats. This is all matching shows returned by the source for the selected city/date/platform, not a guarantee of every cinema in the city.

### Important validation limits

The WARP connectivity test proves access to the BMS movie page and showtimes endpoint, but it does **not** prove that the individual BMS seat-layout endpoint works through WARP. The updated workflow has now successfully captured three real BMS seat maps through WARP. The collector discovers available dates, inventories showtimes for each date, then requests full seat maps with `--all`. It compares discovered show IDs against seat-map show IDs, records warnings and missing maps, and preserves partial data for diagnosis. This broader run still needs to be executed and verified. Coverage means all matching showtimes returned by the selected providers, not a guarantee that every Chennai cinema is indexed by BMS or District.

Seatfinder reports statuses such as available, accessible, booked, held and unknown. Confirmed booked counts use the `booked` status only; `held` remains separate and is not treated as a confirmed sale. The face-value estimate uses priced booked seats only and excludes convenience fees, taxes, discounts and seats without an individual price. Blocked-seat classification and actual ticket sales must be validated separately before calculating occupancy or gross. The artifact contains the raw `live_seat_snapshot.json` plus `collection_summary.json` with the source timestamp, show counts, seat totals and raw-file SHA-256. A successful GitHub Actions job alone does not prove that every cinema or show was collected; compare returned show counts and warnings before treating coverage as complete.


## Multi-date BMS seat history

The **Live Seat Snapshot** workflow now accepts:
- `all` (default): discovers the movie's available dates, then collects every returned date separately.
- `earliest`: collects only the earliest discovered date.
- `YYYY-MM-DD`: collects only that exact date.

The workflow runs the existing read-only SeatFinder collector through the tested WARP SOCKS5 route. It saves one raw JSON file per date under `output/snapshots/`, plus `output/history_summary.json`.

### Historical database

Successful runs restore and update `data/tracker.sqlite3`, then persist the compressed database as the `tracker-db-latest` GitHub Release asset. The database is no longer committed to Git history because it grows beyond GitHub's single-file limit. The workflow also keeps a 90-day run artifact for raw snapshots and audit summaries. Tables:
- `collection_runs`: capture time and query metadata.
- `show_snapshots`: per-session venue, start time, format, category price range, capacity, available and confirmed-booked counts, occupancy and priced-booked-seat estimate. Its key includes the source platform so BMS and District IDs cannot overwrite each other.
- `seat_snapshots`: per-seat row, label, status, category and price, keyed by platform + show + seat.
- `seat_movements`: changes against the previous stored capture for the same platform, show and seat (newly booked, reopened/reversed, or other status change).

The face-value estimate sums prices only for booked seats where SeatFinder supplied an individual seat price. It excludes convenience fees, taxes, discounts and missing prices; it is not reported as confirmed gross. Unknown seats remain separate and are not counted as booked.

The first run creates the database but cannot calculate historical movement. Later successful captures of the same show IDs can compare seat states. A full `all` collection can take substantially longer than a one-date run; the workflow has a 6-hour limit. The discovered date list is the providers' returned schedule, not a guarantee of every date or every cinema. A run is marked incomplete if a date fails, a discovered showtime has no returned seat map, or SeatFinder reports source warnings. Artifacts are retained for 90 days; the compressed SQLite history is persisted as a replaceable GitHub Release asset. If that Release does not yet exist, the workflow recovers the database from the saved Run #13 artifact before migrating it.

Do not interpret seat status changes as confirmed ticket sales: seats may be held, released, or changed by the source. Blocked-seat classification and confirmed ticket/gross reporting remain separate future work.

## Screening language and format metadata

The collector stores independent screening dimensions in `show_snapshots` and exports one row per screening to `output/screening_attributes.json`:

- `language_raw` / `language_normalized`: the language value supplied by SeatFinder. District language remains incomplete where session tags contain no language.
- `format_raw`: the provider format value passed through SeatFinder (BMS format attributes / District `scrnFmt`).
- `projection_format`: explicitly detected 2D or 3D; otherwise Unknown.
- `cinema_experience`: explicitly detected experience such as IMAX, EPIQ, INOX Insignia, P[XL], Infinity Vision, ScreenX, 4DX or ICE.
- `screen_raw`: provider screen/auditorium label, retained separately and used as additional evidence for branded experience.
- `presentation_class`: Standard or Premium only when explicitly present in source text; otherwise Unknown.
- `audio_technology`: explicitly detected labels such as Dolby Atmos, DTS:X, Auro 3D, Dolby 7.1 or Dolby 5.1.

These dimensions are independent: IMAX 3D means 3D projection plus IMAX experience; Dolby Atmos is audio technology, not projection. Missing metadata is never silently converted to Standard. The original format and screen labels are preserved for later parser improvements.

The `Screening Metadata Tests` workflow compiles the collector and runs database/normalization tests on relevant pushes. Passing tests validate the schema and normalization logic, not completeness of live BMS/District metadata. Chennai must be re-collected and `screening_attributes.json` audited before these fields are considered production-validated.
