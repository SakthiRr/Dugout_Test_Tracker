# Dugout_Test_Tracker

## Live seat snapshot test

This repository uses the read-only [seatfinder](https://github.com/AyushRajSinghParihar/seatfinder) collector in GitHub Actions to retrieve live showtimes and seat maps from BookMyShow and District.

### Network route

BookMyShow returned HTTP 403 from the ordinary GitHub-hosted runner route. A separate connectivity test proved that Cloudflare WARP can retrieve the BMS Chennai Avengers: Doomsday page (HTTP 200) and its showtimes API (HTTP 200 with JSON data).

The **Live Seat Snapshot** workflow now starts a temporary WARP SOCKS5 proxy and passes it to SeatFinder using `SEATFINDER_PROXY=socks5h://127.0.0.1:1056`. The default test is BookMyShow only, to verify the BMS seat-map path without mixing provider results. You can select `both` or `district` when needed.

### Run it

1. Open the [Live Seat Snapshot workflow](https://github.com/SakthiRr/Dugout_Test_Tracker/actions/workflows/live-seat-snapshot.yml).
2. Tap **Run workflow**.
3. Default collection: **Avengers: Doomsday · Chennai · earliest available date · BookMyShow · all matching shows**.
4. Start the workflow, then open the completed run.
5. Inspect the job log and download the `dugout-live-seat-snapshot` artifact.

The workflow runs on Python 3.12 and allows up to 90 minutes for a full-city collection. WARP is created temporarily for that run and stopped afterward. SeatFinder uses `--all` to request seat maps for every matching show returned by its showtime discovery, requests full seat-map detail, and does not book or hold seats. This is all matching shows returned by the source for the selected city/date/platform, not a guarantee of every cinema in the city.

### Important validation limits

The WARP connectivity test proves access to the BMS movie page and showtimes endpoint, but it does **not** prove that the individual BMS seat-layout endpoint works through WARP. The updated workflow has now successfully captured three real BMS seat maps through WARP. The next run removes the three-show cap and tests all matching shows returned by SeatFinder for the selected city/date. This broader run still needs to be executed and verified.

Seatfinder reports statuses such as available, accessible, booked, held and unknown. Blocked-seat classification and actual ticket sales must be validated separately before calculating occupancy or gross. The artifact contains the raw `live_seat_snapshot.json` plus `collection_summary.json` with the source timestamp, show counts, seat totals and raw-file SHA-256. A successful GitHub Actions job alone does not prove that every cinema or show was collected; compare returned show counts and warnings before treating coverage as complete.
