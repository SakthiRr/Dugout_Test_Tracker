# BMS + District platform capability audit

## Purpose

This workflow captures a bounded sample from both ticketing platforms and inventories the fields actually present in their raw responses. It is separate from the production reporting pipeline: it does not deduplicate shows or calculate box-office totals.

## Inputs

- Movie, city, collection date and platform (default both).
- Use a single date for a controlled audit. Repeat on another date or movie when needed.
- The current collector discovers shows and captures seat maps. This audit therefore consumes the same read-only collection path and retains the raw diagnostics.

## Evidence categories

Every field in `platform_capability_audit.json` is an observed raw JSON path with:
- number and percentage of captured records containing it;
- observed JSON types;
- up to five bounded examples.

Presence is not proof of meaning or complete platform coverage. A field must be semantically validated against the platform UI / known show before it is promoted into a normalized tracker field.

## Fields to investigate

Movie/content identifiers; venue/cinema identifiers and aliases; screen/auditorium identifiers; show/session identifiers; local show date/time and timezone; soundtrack language; subtitle language; projection format; cinema experience; presentation tier; audio technology; seat capacity; seat identifiers/coordinates; seat status; seat category/area IDs; category face value; category availability; discounts/offers; sold/blocked/held/released states; cancellation evidence; booking movement; and historical show availability.

## Interpretation rules

- Keep raw source values alongside normalized values.
- Classify each candidate as Available, Partial, Derivable, Unavailable or Unverified only after review.
- Unknown is a valid result; never infer Standard, language, screen, audio, or sold status from missing data.
- Do not treat opaque IDs as language or other human-readable metadata.
- Do not treat an auditorium name as a cinema experience.
- Seat status and sales counts must be validated separately; a seat becoming unavailable is not automatically a confirmed sale.
- Face value excludes GST, convenience fees and other booking charges.
- The audit output is diagnostic evidence only; it must not feed gross calculations automatically.

## Known limitations

The audit only sees responses returned for the selected movie, city, date and platforms. It cannot prove all cinemas or single screens were discoverable. Fields omitted by the platform or inaccessible to the collector remain unknown. A one-date run cannot recover earlier shows that have already disappeared.
