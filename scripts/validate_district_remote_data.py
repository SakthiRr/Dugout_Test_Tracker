#!/usr/bin/env python3
"""Quality checks for the isolated District remote-browser parsed output.

This report never rewrites source observations or infers sold tickets.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


def number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def projection_hint(raw: Any) -> str | None:
    text = str(raw or "").upper()
    if not text.strip():
        return None
    if re.search(r"\bIMAX\b", text) and re.search(r"\b3D\b", text):
        return "IMAX 3D"
    if re.search(r"\b3D\b", text):
        return "3D"
    if re.search(r"\b2D\b", text):
        return "2D"
    return None


def validate(source: dict[str, Any]) -> dict[str, Any]:
    shows = source.get("shows") or []
    issues: list[dict[str, Any]] = []
    seen: Counter[str] = Counter()
    show_ids = []
    categories_checked = 0
    category_price_missing = 0
    category_capacity_missing = 0
    category_availability_missing = 0
    shows_missing_time = 0
    shows_missing_language = 0
    shows_missing_format = 0
    shows_missing_id = 0
    impossible_availability = 0
    negative_values = 0
    show_category_capacity_mismatches = 0
    show_category_availability_mismatches = 0
    projection_hints = Counter()
    raw_formats = Counter()
    premium_labels = Counter()

    def issue(code: str, severity: str, show: dict[str, Any], **details: Any) -> None:
        issues.append({
            "code": code,
            "severity": severity,
            "show_id": show.get("show_id"),
            "venue_name": show.get("venue_name"),
            "screen": show.get("screen"),
            **details,
        })

    for show in shows:
        sid = str(show.get("show_id") or "")
        if not sid:
            shows_missing_id += 1
            issue("missing_show_id", "error", show)
        else:
            seen[sid] += 1
            show_ids.append(sid)

        timestamp = show.get("starts_at_ist")
        if not timestamp:
            shows_missing_time += 1
            issue("missing_show_timestamp", "warning", show)
        else:
            try:
                datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
            except ValueError:
                issue("invalid_show_timestamp", "error", show, value=timestamp)

        if not show.get("language_raw"):
            shows_missing_language += 1
            issue("missing_language", "warning", show)
        raw_format = show.get("format_raw")
        if not raw_format:
            shows_missing_format += 1
            issue("missing_projection_format", "warning", show)
        else:
            raw_formats[str(raw_format)] += 1
            hint = projection_hint(raw_format)
            if hint:
                projection_hints[hint] += 1
        premium = show.get("premium_label_raw")
        if premium:
            premium_labels[str(premium)] += 1

        categories = show.get("seat_categories") or []
        cap_sum = 0
        avail_sum = 0
        cap_complete = bool(categories)
        avail_complete = bool(categories)
        for category in categories:
            categories_checked += 1
            cap = category.get("capacity")
            avail = category.get("available")
            price = category.get("price")
            if not number(price):
                category_price_missing += 1
                issue("missing_or_non_numeric_price", "warning", show,
                      category=category.get("category"), value=price)
            elif price < 0:
                negative_values += 1
                issue("negative_price", "error", show,
                      category=category.get("category"), value=price)
            if not number(cap):
                category_capacity_missing += 1
                cap_complete = False
            else:
                cap_sum += cap
                if cap < 0:
                    negative_values += 1
                    issue("negative_capacity", "error", show,
                          category=category.get("category"), value=cap)
            if not number(avail):
                category_availability_missing += 1
                avail_complete = False
            else:
                avail_sum += avail
                if avail < 0:
                    negative_values += 1
                    issue("negative_availability", "error", show,
                          category=category.get("category"), value=avail)
                if number(cap) and avail > cap:
                    impossible_availability += 1
                    issue("availability_exceeds_capacity", "error", show,
                          category=category.get("category"),
                          capacity=cap, available=avail)

        total_cap = show.get("total_capacity_reported")
        total_avail = show.get("available_seats_reported")
        if cap_complete and number(total_cap) and cap_sum != total_cap:
            show_category_capacity_mismatches += 1
            issue("show_category_capacity_mismatch", "warning", show,
                  show_total=total_cap, category_sum=cap_sum)
        if avail_complete and number(total_avail) and avail_sum != total_avail:
            show_category_availability_mismatches += 1
            issue("show_category_availability_mismatch", "warning", show,
                  show_total=total_avail, category_sum=avail_sum)

    duplicate_ids = sorted(sid for sid, count in seen.items() if count > 1)
    for sid in duplicate_ids:
        issue("duplicate_show_id", "error", {"show_id": sid}, occurrences=seen[sid])

    errors = sum(item["severity"] == "error" for item in issues)
    warnings = sum(item["severity"] == "warning" for item in issues)
    return {
        "schema_version": 1,
        "validator": "district-remote-data-quality-v1",
        "movie_title": source.get("movie_title"),
        "city": source.get("city"),
        "date": source.get("date"),
        "source_show_count": len(shows),
        "unique_show_id_count": len(set(show_ids)),
        "seat_category_count": categories_checked,
        "summary": {
            "errors": errors,
            "warnings": warnings,
            "missing_show_ids": shows_missing_id,
            "missing_timestamps": shows_missing_time,
            "missing_languages": shows_missing_language,
            "missing_projection_formats": shows_missing_format,
            "missing_or_non_numeric_prices": category_price_missing,
            "missing_category_capacity": category_capacity_missing,
            "missing_category_availability": category_availability_missing,
            "availability_exceeds_capacity": impossible_availability,
            "negative_values": negative_values,
            "show_category_capacity_mismatches": show_category_capacity_mismatches,
            "show_category_availability_mismatches": show_category_availability_mismatches,
            "duplicate_show_ids": duplicate_ids,
        },
        "raw_format_counts": dict(raw_formats.most_common()),
        "projection_hints_only": dict(projection_hints.most_common()),
        "raw_premium_label_counts": dict(premium_labels.most_common()),
        "sales_integrity": {
            "sold_count_verified_available": False,
            "taken_counts_are_sold_counts": False,
            "rule": "Never promote taken_count_unverified to confirmed sold tickets.",
        },
        "issues": issues,
        "quality_status": "error" if errors else ("warning" if warnings else "passed"),
        "note": "Source observations are not modified. Projection hints are provisional; raw format and premium labels remain authoritative source fields.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    source = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = validate(source)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({
        "quality_status": report["quality_status"],
        "show_count": report["source_show_count"],
        "seat_category_count": report["seat_category_count"],
        "summary": report["summary"],
        "report": str(output),
    }, ensure_ascii=False))
    # Data-quality findings are reported, not used to erase a successful collection.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
