# Collector adoption and integration plan

## Objective

Build an India-wide, selected-movie advance-booking tracker by adopting existing collectors where they provide working functionality. Do not treat fixture tests, README claims, or successful CI runs as proof of live provider access.

## Current repository audit

The repository currently contains:
- `.github/workflows/live-seat-snapshot.yml`
- `README.md`

There is no database, normalized collector layer, snapshot history, or dashboard yet.

## Adoption matrix

| Goal | Candidate | Evidence / limitation | Decision |
|---|---|---|---|
| District showtime discovery | Connected District consumer integration | Live showtime query has returned real Chennai showtimes. Detailed results were fewer than the headline cinema count. | Use as a verified reference source; solve a permitted automation bridge before scheduling. |
| District individual seat maps | Connected District consumer integration | Live maps returned individual seats, category prices, capacity, and available/sold/blocked statuses. | Use returned payload as the initial canonical seat-map contract. Read-only seat selection only; never invoke seat-hold actions. |
| BMS individual seat maps | AyushRajSinghParihar/seatfinder | Supports detailed seat maps and row/seat statuses. GitHub-hosted runner received HTTP 403 from provider. | Keep as an adapter candidate, not the production collection route until access works from an authorised environment. |
| BMS showtime/category monitoring | viswanathanTJ/BookMyShow-Monitor | Provides showtime, venue, seat-class, price and availability monitoring. Its documentation warns that GitHub Actions/cloud IPs may be blocked. | Reuse parser/endpoint knowledge after live access is verified. |
| BMS category price extraction | m0han-r/bookmyshow-mcp-webscraper | Parser extracts category-level price and availability. Does not establish individual seat status or actual sales. | Reuse only for category-level fields after live validation. |
| Persistence and booking movement | New Dugout-owned component | Live responses are point-in-time states; historical movement requires repeated snapshots. | Build a source-neutral snapshot store. |

## Canonical data contract

Every collected show should preserve:
- source/platform and capture timestamp
- movie, city, cinema, screen and session identifiers
- show date/time, language and format
- seat label/row, category, price and raw provider status where available
- normalized status: available, sold, blocked, held, accessible, unknown
- source payload or immutable raw-response reference

Do not convert held or unknown seats into sold seats. Do not infer actual ticket sales from a single live seat map. Keep provider-reported status separate from normalized status.

## Acceptance gates

1. **Live source proof:** capture a real response, with source and timestamp; fixtures do not count.
2. **Coverage proof:** record returned cinema/show counts and pagination/completeness evidence. Never equate a headline count with detailed records collected.
3. **Seat-map proof:** validate capacity = available + sold + blocked + held + other explicitly classified statuses, where the provider supplies enough information.
4. **Repeatability:** capture the same show again and compare snapshots without overwriting history.
5. **Automation proof:** run from the intended hosting environment. A GitHub workflow that receives HTTP 403 is a failed collection, not a successful tracker run.

## Immediate next milestone

Create a source-neutral JSON schema and storage model, then implement adapters against actual District and BMS responses. Before enabling scheduled nationwide collection, establish an authorised and reliable route from the collector runtime to each provider.
