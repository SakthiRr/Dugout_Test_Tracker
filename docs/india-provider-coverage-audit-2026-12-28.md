# India provider coverage audit — 2026-12-28

## Scope and method

- Sample title: Avengers: Doomsday (District movie ID `176735`).
- Show date: 2026-12-28 (India time).
- District checks used the connected District MCP read-only operations:
  1. `consumer.location_search` to resolve each city to a city-level point.
  2. `consumer.movie_showtimes` with the sample movie ID, date and city coordinates.
- No booking, seat hold, payment, private account data, proxy, VPN, or access-control workaround was used.
- District's public MCP manifest states third-party apps are not currently allowed on top of District MCP for security/legal reasons; the public AI-client integration does not itself grant this project an unattended GitHub collection licence: https://github.com/Eternal-District/mcp-server-manifest
- District's public MCP page describes movie/showtime discovery, languages, formats, prices and seats-left as supported capabilities: https://studio.district.in/mcp/

## District results

| Target | District city name | City ID / key if exposed | Cinemas returned | Sessions returned | Languages returned |
|---|---|---|---:|---:|---|
| Greater Mumbai | Mumbai | 20 / mumbai | 15 | 75 | English, Hindi |
| Delhi | Delhi/NCR | 9 / delhi-ncr | 15 | 47 | English, Hindi |
| Bengaluru | Bengaluru | 4 / bengaluru | 15 | 91 | English, Hindi, Telugu |
| Hyderabad | Hyderabad | 12 / hyderabad | 15 | 47 | English, Hindi |
| Ahmedabad | Ahmedabad | 1 / ahmedabad | 15 | 58 | Hindi, English |
| Chennai | Chennai | 34 / chennai | 15 | 18 | Tamil, English, Hindi |
| Kolkata | Kolkata | 15 / kolkata | 15 | 32 | Hindi, English |
| Surat | Surat | Not exposed in returned popular-city list | 15 | 65 | Hindi, English |
| Pune | Pune | 23 / pune | 15 | 78 | English, Hindi |
| Jaipur | Jaipur | Not exposed in returned popular-city list | 15 | 54 | Hindi, English |
| Lucknow | Lucknow | Not exposed in returned popular-city list | 15 | 67 | Hindi, English |
| Kanpur | Kanpur | Not exposed in returned popular-city list | 7 | 20 | Hindi, English |
| Nagpur | Nagpur | Not exposed in returned popular-city list | 3 | 10 | Hindi, English |
| Indore | Indore | Not exposed in returned popular-city list | 15 | 74 | Hindi, English |
| Thane | Thane | Not exposed in returned popular-city list | 15 | 49 | English, Hindi |\n| Bhopal | Bhopal | Not exposed in returned popular-city list | 5 | 18 | Hindi, English |\n| Visakhapatnam | Visakhapatnam | Not exposed in returned popular-city list | 7 | 20 | English, Telugu |\n| Patna | Patna | Not exposed in returned popular-city list | 7 | 20 | Hindi, English |\n| Vadodara | Vadodara | Not exposed in returned popular-city list | 15 | 42 | Hindi, English |\n| Pimpri-Chinchwad | Pimpri-Chinchwad place point | No canonical city ID returned | 15 | 72 | English, Hindi |

**Interpretation:** 20/20 tested locations returned at least one cinema/session for this title/date. This is evidence of a working District discovery route for these city points, not proof of full city inventory. Several responses returned exactly 15 cinemas, suggesting a response cap or limited page; counts must not be treated as city totals. Even the smaller counts for Kanpur and Nagpur are not declared exhaustive. The District city list returned only a subset of city IDs/keys in its first visible page; coordinate-based showtime lookups succeeded for all 20. Pimpri-Chinchwad resolved only as a place point, and its result set overlaps Pune (including venues in both areas), demonstrating why city labels cannot be used as the sole deduplication key.

## BMS status

- BMS coverage is **not verified by this audit**.
- Publicly available community documentation describes internal `GETREGIONS`, `QUICKBOOK`, venue and showtime endpoints, but it is not official BMS API documentation and does not establish permission or current availability: https://github.com/wrap-away/BMS-API-Documentation
- A community BMS scraper/MCP project also exists, but it is third-party code, not a BMS-authorised API: https://github.com/m0han-r/bookmyshow-mcp-webscraper
- Previous project tests encountered 403 responses on direct collection routes. No attempt was made to evade those controls.
- BookMyShow's published terms state that scraping its data is not allowed without express written permission: https://in.bookmyshow.com/terms-and-conditions. The tracker must therefore keep BMS automation disabled unless permission or an authorised feed is obtained.
- Therefore BMS remains `not_verified` for all 15 cities in the registry.

## Registry policy

- The 20 successful District probes are recorded under each target's `provider_coverage.district`.
- BMS remains `not_verified`.
- The city `enabled` flags are unchanged: Chennai remains the only trial-enabled city. Provider discovery evidence alone does not establish full coverage, reliable pagination, seat-map availability, or gross-quality readiness.
- No city is enabled for BMS based on unofficial endpoint documentation.
- Municipal targets are a prioritised seed, not a complete list of Indian cinema markets. Nearby municipal areas can overlap; venue/session deduplication must use stable provider identifiers and explicit equivalence records.

## Next validation gates

1. Establish District result pagination/continuation and whether each city response is complete.
2. Validate one show through the entire permitted chain: showtime -> seat map -> category prices/status, with stable cinema/session identifiers.
3. Confirm whether the District MCP terms/permissions allow the intended recurring automated collection before connecting it to a scheduled GitHub collector. The public MCP page is designed for connected AI apps; it does not by itself grant a third-party unattended scraping licence.
4. Validate BMS only through an authorised/approved route; otherwise keep its provider status blocked/not verified.
5. Add broader Tier 2/3 cinema markets beyond the 46 million-plus municipal candidates.
