# District Route Lab (isolated)

This experiment is confined to `district-route-lab`. It does not edit, trigger, or import data into the production live-snapshot workflow.

## Four GitHub Actions routes

1. **SeatFinder + verified WARP** — same pinned SeatFinder collector as the baseline. It runs only after WARP is verified; no direct fallback.
2. **Direct District HTTP** — plain HTTPS request to the public District movie page from a GitHub runner, without proxy, cookies, or credentials. This measures page reachability only.
3. **SeatFinder + direct GitHub network** — same collector with no proxy. This tests whether provider APIs work from the ordinary Actions runner.
4. **District fmtGrpId discovery** — fetches the movie page, extracts `fmtGrpId` language/format groups from `__NEXT_DATA__`, and requests each group separately.

Each route uploads a separate artifact. The comparison job consolidates route statuses and preserves raw evidence. A page-level 403 does not prove that all provider APIs are blocked.

## Route 5: GitHub Copilot Cloud Agent + District MCP

This is a separate GitHub Copilot experiment, not a normal Actions job. GitHub's repository MCP configuration is configured in repository Settings → Copilot → MCP servers, not by adding a workflow YAML file. Copilot can use configured MCP tools autonomously, so only read-only tools should be enabled.

District's official endpoint is `https://mcp-server.district.in/v2/mcp`. District lists ChatGPT, Claude, Cursor, VS Code and Claude Code as supported clients, and says other web apps cannot sign in until District enables them. GitHub Copilot is not listed as a supported client. GitHub's repository-level Copilot MCP configuration currently does not support remote MCP servers using OAuth. Therefore this route is a compatibility/authorisation test only; do not try to bypass District sign-in or client restrictions.

A read-only agent profile is included at `.github/agents/district-mcp-audit.agent.md`. If the District MCP connection is not already authorised and usable in Copilot, report blocked/unavailable and stop. Never call booking/hold/payment/cancellation tools.

## Comparison discipline

- Use the same movie, city and date for all routes.
- Keep source outputs separate. Do not merge sessions until identity matching is validated.
- Match by session ID where available, then cinema identity + date + local start time + projection/experience.
- Do not treat catalogue languages as proof of city/date showtimes.
- Do not calculate gross from this route experiment.
- Preserve raw response evidence and record 401/403/429, timeouts and parse failures explicitly.
- No residential proxy, cookie reuse, private credential extraction, or access-control bypass.

## Run

Open Actions → **District Route Lab (Isolated)** → Run workflow, choose branch `district-route-lab`, and use the same movie/city/date inputs.

Workflow:
https://github.com/SakthiRr/Dugout_Test_Tracker/actions/workflows/district-route-lab.yml?branch=district-route-lab

Default test: Avengers: Doomsday / Chennai / 2026-12-26.
