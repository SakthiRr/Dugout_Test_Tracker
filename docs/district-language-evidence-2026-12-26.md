# District language evidence — 2026-12-26

## Scope

- Movie: Avengers: Doomsday
- District movie ID: `176735`
- City: Chennai
- Date: 2026-12-26
- Source: District MCP read-only catalogue, discovery and movie-showtime responses, plus user manual page verification.

## Findings

### Catalogue metadata

District movie details list these catalogue languages:

- English
- Hindi
- Tamil
- Telugu

This is a movie-level catalogue attribute. It does not prove that a bookable show exists in every language for a given city/date.

### Actual showtime response

The Chennai showtime response for 2026-12-26 exposed these language options:

- Tamil — 20 sessions across 15 cinemas
- English — previously verified as available in the same date/city query
- Hindi — no sessions returned for this date
- Telugu — no language option and no sessions returned

The user independently checked the District movie page and confirmed that no Telugu shows were listed for Avengers: Doomsday in Chennai on 2026-12-26.

### Positive control: Telugu support exists

Two Telugu-language movies were queried through the same District movie-showtime operation, city coordinates and date:

| Movie | District ID | Language returned | Sessions | Cinemas |
|---|---:|---|---:|---:|
| Reality | 235531 | Telugu | 3 | 3 |
| Dada | 224943 | Telugu | 4 | 4 |

Each positive-control response exposed a Telugu language option with a movie-specific language ID and sessions explicitly marked Telugu. Passing either movie's Telugu language ID into the Doomsday request did not switch Doomsday to Telugu; it returned the default Tamil response. Treat language IDs as movie-specific, not global.

## Interpretation

For Avengers: Doomsday in Chennai on 2026-12-26, Telugu is **catalogue-listed but not listed as a bookable showtime language**. The user's manual page check agrees with the API result.

This does not establish that Telugu is unavailable in every city or on every date.

## Tracker rules

Keep these concepts separate:

1. `catalogue_languages`: movie-level language metadata from the movie-details/catalogue response.
2. `showtime_languages`: languages explicitly returned on one city/date's actual showtime records.
3. `showtime_language_status`: evidence status for each movie/city/date/platform combination.

Recommended statuses:

- `confirmed_sessions`: one or more sessions explicitly identify the language.
- `not_listed_for_city_date`: catalogue may list the language, but the showtime response and page expose no sessions for this city/date.
- `catalogue_only`: language is present only in movie-level metadata; no showtime query has been completed.
- `unknown`: source response is blocked, incomplete, or ambiguous.

Do not convert a missing language filter into a zero without checking the showtime response and, where possible, the public page. Do not count catalogue languages as screening languages. Preserve the raw response and query date.

## Production impact

This is evidence and a data-model rule only. It does not alter the live snapshot workflow, collector execution, seat counts, gross calculations, or production database.


## Implementation in the experimental branch

The experimental tracker branch now includes a separate `movie_language_evidence` SQLite table and `output/movie_language_evidence.json` export. Each row is scoped to run, platform, city, movie, date and language, and stores catalogue presence, explicit session count, raw labels, status and evidence.

Status rules are conservative:

- `confirmed_sessions`: one or more show records explicitly identify the language.
- `not_listed_for_city_date`: the collection completed without missing seat maps or actionable warnings, the language is explicitly in movie-level catalogue metadata, and no session used it.
- `unknown`: collection was incomplete or language evidence was absent/ambiguous.

The collector reads catalogue languages only from explicit movie/event-level `languages` or `language` fields. It does not treat a language found only on a show record as catalogue metadata. If the collector does not receive movie-level catalogue metadata, it leaves that dimension unpopulated rather than guessing.

This implementation is experimental and is not merged into `main`; it does not alter the production live snapshot workflow.
