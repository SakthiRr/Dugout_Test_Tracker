# District remote-browser proof of concept

This is a separate District collection route. It does **not** modify or invoke SeatFinder.

## Why this exists

The direct Python request from GitHub Actions returned HTTP 403. This proof of concept moves the actual page navigation to a managed Chromium browser hosted by Browserless. GitHub Actions only controls the browser and stores the result.

A remote browser is a different network route, not a guarantee of access. District may still return 403 or another restriction.

## One-time setup (Android friendly)

1. Create a free Browserless account at https://www.browserless.io/ and copy an API token from its dashboard.
2. In this repository open **Settings → Secrets and variables → Actions → New repository secret**.
3. Name the secret exactly `BROWSERLESS_TOKEN` and paste the token as its value. Never put the token in workflow inputs, code, or chat.
4. Open **Actions → District Remote Browser Proof of Concept → Run workflow**.
5. Test one movie, one city, one date, using the exact District movie-page URL. Do not run a multi-city batch yet.

Browserless documents Playwright remote connections at https://docs.browserless.io/overview/getting-started/connect-playwright. Its free tier/session limits can change; check the account dashboard before repeated runs.

## What success means

- `http_status` must be a successful HTTP response.
- `district_page_payload.html` must contain the page's `__NEXT_DATA__`.
- `district_parsed.json` must contain actual venue/show records.
- `result.json` reports the outcome and explicitly records that SeatFinder was not used.

A successful page load with zero shows is not proof of a useful data feed. Category availability/taken values are not confirmed sold-only counts and must not be treated as verified gross.

## Limits

- One page per run to keep the free browser session short and control usage.
- This only tests District showtime/page payload access. It does not collect seat maps or confirm sold seats.
- No automatic retries, CAPTCHA solving, proxy rotation, or attempts to defeat access controls.
