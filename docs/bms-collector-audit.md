# BookMyShow collector audit

Status: source-code audit completed; live BMS access from our current GitHub runner is not verified and has previously returned HTTP 403.

## Decision

Adopt two existing projects as complementary components rather than rebuilding BMS collection:

1. **Showtime discovery and category-level inventory: [BookMyShow Monitor](https://github.com/viswanathanTJ/BookMyShow-Monitor)**
   - Calls BMS `/api/movies-data/v4/showtimes-by-event/primary-dynamic`.
   - Parses bookable dates, venues, showtimes, language/format variants, seat classes, prices and category availability.
   - Has a plain-HTTP collector and a Playwright browser fallback.
   - Its README and workflow explicitly warn that Cloudflare blocks datacenter/GitHub Actions IPs. The browser fallback in its GitHub Actions workflow is still headless; it is not a guarantee of bypassing the challenge.
   - Its own REST API bearer token protects the monitor we host; it is not a BMS API key.

2. **Individual seat-map extraction: [SeatFinder](https://github.com/AyushRajSinghParihar/seatfinder)**
   - Resolves movie/city/showtime information and requests BMS `GETSEATLAYOUT` through `https://services-in.bookmyshow.com/doTrans.aspx`.
   - Decodes the returned `strData` AES-CBC payload and parses seat rows, labels, area/category codes and seat statuses.
   - Its current status mapping treats codes 1 and 4 as available, code 2 as booked, omits code 0, and maps unrecognised codes to unknown. Do not reinterpret unknown as blocked or sold.
   - Area prices are matched from the showtime/category data. Its current parser does not provide a verified distinct blocked-seat classification.
   - Requires a working BMS seat-layout decryption key; the project documents that the key may rotate.

## Not selected as the primary collector

[BookMyShow MCP Webscraper](https://github.com/m0han-r/bookmyshow-mcp-webscraper) is useful as a secondary parser/reference for movie discovery, showtimes, venue metadata and category-level prices. Its inspected seat-map parser reads category-level `detail` data, not individual seat rows. Its README examples and offline fixture tests are not proof of live access. It overlaps with BookMyShow Monitor, so we should not add it as a third runtime dependency unless it solves a specific gap.

[Nikhil-Wagh/BookMyShow-API](https://github.com/Nikhil-Wagh/BookMyShow-API) is unmaintained and its README says the API is not live yet; its `yourserver.com` URL is a placeholder. Do not integrate it.

## BMS endpoints and credentials

- Showtime endpoint observed in BookMyShow Monitor source: `/api/movies-data/v4/showtimes-by-event/primary-dynamic`.
- Seat-layout endpoint used by SeatFinder: `services-in.bookmyshow.com/doTrans.aspx`, with `strCommand=GETSEATLAYOUT`.
- These are private/internal web-client endpoints, not a documented public self-service BMS API.
- No BMS-issued API key was found in these project instructions. That does not mean requests are unrestricted: Cloudflare/network challenges and the seat-layout decryption key remain separate issues.
- A bearer token configured for BookMyShow Monitor secures its own REST API only; it does not authorise access to BMS.

## Integration contract for Dugout

Normalize each BMS response into the shared provider-neutral schema:

- movie: BMS event code, title, language and format
- cinema: BMS venue code and display name
- show: session ID, date/time, screen/format and source URL
- category: source category code/name, price, category availability and sold-out flag
- seat: row, seat number, area/category, parsed status, source status code
- snapshot: captured timestamp, raw-response reference/hash, parser version and collection outcome

Preserve source status codes. Keep `unknown` separate from `blocked`. Do not calculate exact tickets sold from coarse category availability or filling-fast labels. A seat map can support an inventory estimate, but sales/gross need validated status semantics and ticket-price/fee rules. Record convenience fees separately where actually returned.

## Acceptance test before nationwide rollout

1. Run a BMS Chennai movie/date test from a network that can reach BMS.
2. Capture the raw showtime response and prove date, venue, session, language, format and category price extraction.
3. For one returned session, capture the raw `GETSEATLAYOUT` response and prove decryption and seat-row parsing.
4. Reconcile parsed seat totals against the provider's displayed seat map; retain unknowns and excluded seats explicitly.
5. Repeat the same test from GitHub Actions. If GitHub receives 403, mark the source as blocked; do not retry the same runner configuration as if it were a parser failure.
6. Only after the live test passes should the collector feed the shared database and historical snapshots.

## Current blocker

The project code is reusable, but our previous GitHub-hosted SeatFinder run received HTTP 403 from BMS/District. The chat's District connection is not a reusable BMS credential or a bridge for GitHub Actions. We still need a permitted, reliable execution environment for BMS requests. Do not claim BMS live collection is complete until the acceptance test above passes.
