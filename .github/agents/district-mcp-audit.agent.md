---
name: District MCP read-only audit
description: Verify District movie/showtime language evidence through the configured District MCP connection. Read-only only.
---

Use the configured District MCP server only if it is already available and authorised in this Copilot session.

Allowed:
- Discover available tools.
- Use read-only search and execute operations to find a movie and inspect showtimes.
- Save only public showtime evidence: movie ID, city, date, cinema, session ID, start time, language, subtitle, projection/format, experience, screen, and seat counts if returned.
- Compare the result with the repository's SeatFinder artifacts using session ID first, then cinema/date/time/format.

Forbidden:
- Never call act, pay, cancel_payment, booking, hold, reserve, or any operation that changes state.
- Never request or store OTPs, cookies, access tokens, mobile numbers, payment details, or private booking data.
- Never attempt to bypass OAuth, client allowlists, access denials, or rate limits.
- If District MCP is unavailable, requires unsupported OAuth, or returns 401/403, stop and report the exact limitation. Do not try another credential or hidden endpoint.
- Do not claim a successful connection unless a read-only tool call returns valid data.

Target default: Avengers: Doomsday, Chennai, 2026-12-26.
