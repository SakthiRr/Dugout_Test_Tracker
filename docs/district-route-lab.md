# District Route Lab (isolated experiment)

This workflow lives on branch `district-route-lab`. It does not edit or invoke the production live snapshot workflow.

## Routes covered
1. SeatFinder's pinned District provider collector through WARP. This route runs only when WARP is verified. There is deliberately no direct-network fallback.
2. Chromium headless mobile-UA page inspection.
3. Playwright Chromium page/network capture.
4. District mobile-web page and its observed embedded/network data (captured by routes 2 and 3).
5. District `fmtGrpId` language/format-group discovery via the existing V3 probe.
6. Dugout MCP is an independent connected-app operation and must be run from ChatGPT, not from a GitHub runner. A GitHub job cannot impersonate the user's connected MCP session.
7. Android mobile-network comparison is a user-side test; use the steps below and do not expose credentials, cookies, guest tokens or personal account data.

## Run
Open Actions → **District Route Lab (Isolated)** → Run workflow. Use the same movie, city and date for comparisons. Default is Avengers: Doomsday / Chennai / 2026-12-26.

Workflow URL:
https://github.com/SakthiRr/Dugout_Test_Tracker/actions/workflows/district-route-lab.yml?branch=district-route-lab

## Android comparison
On Android, open the District movie page in Chrome on the same normal connection used for everyday browsing. Record only:
- whether the movie page opens,
- whether showtimes are visible,
- whether language/format selectors appear,
- whether selecting a language or format changes the listed sessions.

Do not copy or share authentication cookies, tokens, payment details or private account data. This manual page check is not equivalent to a raw API test; it complements the GitHub evidence.

## Interpretation
- A WARP result is valid only if Cloudflare trace reports `warp=on`. Otherwise baseline is marked not executed.
- Page HTML success is not proof of showtime API or seat-map API success.
- `fmtGrpId` discovery can only report groups visible in the fetched page. A 403 means the probe was blocked before group inspection, not that District has no language metadata.
- Accessible seats are kept distinct from available and booked.
- No gross is calculated and no experimental output is imported into the tracker.
- Keep raw artifacts; compare identical show IDs/session IDs wherever possible.
- Do not use these tests to circumvent access controls. Prefer approved access or provider support if blocked.

## Initial connected MCP check (2026-12-26)
The read-only search operation was discovered and invoked, but searching for Avengers: Doomsday returned a different title (Avengers: Secret Wars). No showtime request was made for that mismatched result. Treat the MCP route as unresolved until the correct movie is returned.

## Scope of this first lab version
The Chromium and Playwright jobs inspect the District movie page and capture embedded data / network activity. They are a first browser-access comparison, not yet a guaranteed replay of the two SeatFinder API calls. A page-level 403 means the browser cannot observe the page's own requests from this runner; it does not prove the API endpoints are inaccessible through the working collector route.
