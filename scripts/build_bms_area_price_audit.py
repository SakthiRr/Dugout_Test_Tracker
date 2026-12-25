#!/usr/bin/env python3
"""Build per-show, per-venue BMS seat-area to ticket-price evidence.

Exact label matches are reported as verified candidates. Ordinal relationships are
kept explicitly unverified and are never used by the gross calculator.
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def norm(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).split())


def categories_for(record):
    out = []
    for c in record.get("parsed_categories") or []:
        raw = c.get("source_data") or {}
        label = c.get("label") or raw.get("seatType") or raw.get("priceDesc") or ""
        price = c.get("price")
        if price is None:
            price = raw.get("curPrice", raw.get("price"))
        out.append({
            "category_price_code": str(c.get("code") or ""),
            "price_description": str(label),
            "ticket_face_value": price,
            "currency": "INR",
            "availability": c.get("availability") or raw.get("seatAvalibility") or "",
            "category_uuid": raw.get("uuid") or "",
            "source_ids": c.get("source_ids") or {},
            "source_data": raw,
        })
    return out


def areas_for(record):
    decoded = record.get("decoded_layout") or ""
    area_section = decoded.split("||", 1)[0]
    out = []
    seen = set()
    for token in area_section.split("|"):
        parts = token.split(":")
        if len(parts) < 4:
            continue
        name, provider_id, area_code = parts[:3]
        key = (name, provider_id, area_code)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "seat_area_description": name,
            "provider_area_id": provider_id,
            "seat_area_code": area_code,
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--categories", default="output/diagnostics/bms_categories.jsonl")
    ap.add_argument("--layouts", default="output/diagnostics/bms_seat_layouts.jsonl")
    ap.add_argument("--output", default="output/bms_area_price_audit.json")
    args = ap.parse_args()

    category_index = defaultdict(list)
    for line in Path(args.categories).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        key = (record.get("venue_code"), record.get("session_id"), record.get("date_code"))
        category_index[key].append(record)

    rows = []
    paired = 0
    unmatched_layouts = []
    for line in Path(args.layouts).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        layout = json.loads(line)
        match = re.match(r"bms\|([^|]+)\|([^|]+)\|(\d+)", layout.get("show_id", ""))
        if not match:
            continue
        key = (match.group(1), match.group(2), match.group(3))
        category_records = category_index.get(key, [])
        if not category_records:
            unmatched_layouts.append(layout.get("show_id"))
            continue
        paired += 1
        # If multiple category records exist for the same show, retain each
        # distinct parsed category once, in source order.
        cats = []
        seen_cats = set()
        for record in category_records:
            for c in categories_for(record):
                sig = (norm(c["price_description"]), c["ticket_face_value"], norm(c["availability"]), c["category_price_code"])
                if sig not in seen_cats:
                    seen_cats.add(sig)
                    cats.append(c)
        areas = areas_for(layout)
        used = set()
        area_matches = {}
        # Only a literal normalized name match is treated as verified here.
        for ai, area in enumerate(areas):
            candidates = [ci for ci, cat in enumerate(cats)
                          if norm(area["seat_area_description"]) == norm(cat["price_description"])]
            if len(candidates) == 1 and candidates[0] not in used:
                area_matches[ai] = (candidates[0], "exact_area_description", "verified_name_only")
                used.add(candidates[0])
            elif len(candidates) > 1:
                area_matches[ai] = (None, "ambiguous_exact_description", "unresolved")
        # If remaining counts are equal, expose positional correspondence only
        # as a hypothesis. It is not eligible for price/gross calculation.
        remaining_areas = [i for i in range(len(areas)) if i not in area_matches]
        remaining_cats = [i for i in range(len(cats)) if i not in used]
        if len(remaining_areas) == len(remaining_cats) and remaining_areas:
            for ai, ci in zip(remaining_areas, remaining_cats):
                area_matches[ai] = (ci, "same_show_order_hypothesis", "candidate_unverified")

        for ai, area in enumerate(areas):
            result = area_matches.get(ai)
            cat = cats[result[0]] if result and result[0] is not None else None
            rows.append({
                "platform": "bms",
                "show_id": layout.get("show_id"),
                "venue_id": layout.get("venue_id"),
                "venue_name": layout.get("venue_name"),
                "show_date": (layout.get("starts_at") or "")[:10],
                "starts_at": layout.get("starts_at"),
                **area,
                "price_code": area["seat_area_code"],
                "category_price_code": cat["category_price_code"] if cat else "",
                "price_description": cat["price_description"] if cat else "",
                "ticket_face_value": cat["ticket_face_value"] if cat else None,
                "currency": cat["currency"] if cat else "INR",
                "category_uuid": cat["category_uuid"] if cat else "",
                "category_availability": cat["availability"] if cat else "",
                "category_source_ids": cat["source_ids"] if cat else {},
                "category_source_data": cat["source_data"] if cat else {},
                "match_method": result[1] if result else "no_candidate",
                "mapping_status": result[2] if result else "unresolved",
                "eligible_for_gross": bool(result and result[2] == "verified_name_only"
                                           and cat and isinstance(cat["ticket_face_value"], (int, float))
                                           and cat["ticket_face_value"] > 0),
            })

    # Promote a same-show ordering hypothesis only when the exact same
    # area-code -> category-description relationship repeats across at least
    # two distinct shows at this venue, and the reverse mapping is also unique.
    forward = defaultdict(lambda: defaultdict(set))
    reverse = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if row["match_method"] == "same_show_order_hypothesis" and row["price_description"]:
            venue = row["venue_id"]
            code = row["seat_area_code"]
            desc = norm(row["price_description"])
            forward[(venue, code)][desc].add(row["show_id"])
            reverse[(venue, desc)][code].add(row["show_id"])
    for row in rows:
        if row["mapping_status"] != "candidate_unverified":
            continue
        venue = row["venue_id"]
        code = row["seat_area_code"]
        desc = norm(row["price_description"])
        shows = forward[(venue, code)].get(desc, set())
        reverse_codes = reverse[(venue, desc)]
        if (len(shows) >= 2 and len(forward[(venue, code)]) == 1
                and len(reverse_codes) == 1 and code in reverse_codes):
            row["mapping_status"] = "verified_venue_consensus"
            row["match_method"] = "repeated_same_venue_show_consensus"
            row["consensus_show_count"] = len(shows)
            row["eligible_for_gross"] = bool(
                isinstance(row["ticket_face_value"], (int, float))
                and row["ticket_face_value"] > 0
            )
        else:
            row["consensus_show_count"] = len(shows)

    counts = Counter(r["mapping_status"] for r in rows)
    venue_summary = defaultdict(Counter)
    for r in rows:
        key = (r["venue_id"], r["venue_name"])
        venue_summary[key][r["mapping_status"]] += 1
    payload = {
        "schema_version": 1,
        "purpose": "Per-venue, per-show BMS seat-area and category-price evidence. Unverified candidates are never used for gross.",
        "diagnostics_category_records": sum(len(v) for v in category_index.values()),
        "diagnostics_show_keys": len(category_index),
        "seat_layout_records": paired + len(unmatched_layouts),
        "paired_show_layouts": paired,
        "unmatched_layout_show_ids": unmatched_layouts,
        "area_rows": len(rows),
        "mapping_status_counts": dict(counts),
        "venue_summary": [
            {"venue_id": vid, "venue_name": name, **dict(c)}
            for (vid, name), c in sorted(venue_summary.items(), key=lambda x: (x[0][1] or ""))
        ],
        "rows": rows,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "diagnostics_category_records", "diagnostics_show_keys",
        "seat_layout_records", "paired_show_layouts", "area_rows",
        "mapping_status_counts"
    )}, ensure_ascii=False))


if __name__ == "__main__":
    main()
