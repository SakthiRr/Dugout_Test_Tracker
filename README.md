# Dugout_Test_Tracker

## Live seat snapshot test

This repository uses the read-only [seatfinder](https://github.com/AyushRajSinghParihar/seatfinder) collector in GitHub Actions to test BookMyShow and District.

### Run it

1. Open the **Actions** tab.
2. Select **Live Seat Snapshot**.
3. Tap **Run workflow**.
4. Enter a movie, city, date and source platform.
5. Open the completed run and download the `dugout-live-seat-snapshot` artifact.

Default test: **Dune: Part Three · Chennai · earliest available date · both platforms · up to 10 shows**.

The workflow runs on Python 3.12 and requests full seat-map detail. It does not book or hold seats. The JSON artifact is the raw collector output; it is not treated as verified box-office sales. Seatfinder reports statuses such as available, accessible, booked, held and unknown. Blocked-seat classification and actual ticket sales must be validated separately before calculating occupancy or gross.

This is an initial live integration test, not yet a nationwide tracker. A successful GitHub Actions job alone does not prove that every cinema or show was collected.
