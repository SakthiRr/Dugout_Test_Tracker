#!/usr/bin/env python3
"""Create a derived, quality-gated District dataset without changing raw observations."""
from __future__ import annotations
import argparse, copy, json, re
from pathlib import Path
from typing import Any

def tokens(*values: Any) -> str:
    return " ".join(str(v or "") for v in values).upper()

def classify_projection(raw: Any) -> str:
    value = tokens(raw)
    if re.search(r"\bIMAX\b", value) and re.search(r"\b3D\b", value): return "IMAX 3D"
    if re.search(r"\bIMAX\b", value): return "IMAX"
    if re.search(r"\b3D\b", value): return "3D"
    if re.search(r"\b2D\b", value): return "2D"
    return "unknown"

def classify_experience(*raw_values: Any) -> list[str]:
    value = tokens(*raw_values)
    found = []
    rules = [
        (r"\bIMAX\b", "IMAX"),
        (r"\b4DX\b", "4DX"),
        (r"SCREEN\s*X", "ScreenX"),
        (r"\bEPIQ\b", "EPIQ"),
        (r"\bINSIGNIA\b", "INOX Insignia"),
        (r"\bP\s*\[?XL\]?\b|\bPXL\b", "P[XL]"),
        (r"\bBIGPIX\b", "BIGPIX"),
        (r"\bDOLBY\s*ATMOS\b|\bATMOS\b", "Dolby Atmos"),
        (r"\bDOLBY\b", "Dolby Audio"),
        (r"\bRGB\s*LASER\b", "RGB Laser"),
        (r"\bLASER\b", "Laser Projection"),
        (r"\bCHRISTIE\b", "Christie Projection"),
        (r"\bVIVE\s*AUDIO\b", "Vive Audio"),
    ]
    for pattern, label in rules:
        if re.search(pattern, value) and label not in found: found.append(label)
    return found

def classify_presentation(experiences: list[str]) -> str:
    premium = {"IMAX", "4DX", "ScreenX", "EPIQ", "INOX Insignia", "P[XL]", "BIGPIX"}
    if any(x in premium for x in experiences): return "premium_experience"
    if experiences: return "enhanced_standard"
    return "unknown"

def valid_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)

def enrich(source: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(source)
    quarantined = 0
    eligible_shows = 0
    for show in result.get("shows", []):
        raw_premium = show.get("premium_label_raw")
        raw_audi = show.get("screen_audio_experience_raw")
        show["projection_normalized"] = classify_projection(show.get("format_raw"))
        show["experience_technology_normalized"] = classify_experience(raw_premium, raw_audi)
        show["presentation_class_normalized"] = classify_presentation(show["experience_technology_normalized"])
        category_rows = show.get("seat_categories") or []
        all_categories_valid = bool(category_rows)
        cap_sum = avail_sum = 0
        for category in category_rows:
            cap, avail = category.get("capacity"), category.get("available")
            flags = []
            if not valid_number(cap): flags.append("missing_or_invalid_capacity")
            elif cap < 0: flags.append("negative_capacity")
            if not valid_number(avail): flags.append("missing_or_invalid_availability")
            elif avail < 0: flags.append("negative_availability")
            if valid_number(cap) and valid_number(avail) and avail > cap:
                flags.append("availability_exceeds_capacity")
            category["quality_flags"] = flags
            category["occupancy_eligible"] = not flags and valid_number(cap) and cap > 0
            category["available_validated"] = avail if not flags else None
            category["unavailable_count_unverified"] = (
                cap - avail if category["occupancy_eligible"] else None
            )
            if flags:
                quarantined += 1
                all_categories_valid = False
            else:
                cap_sum += cap
                avail_sum += avail
        reported_cap = show.get("total_capacity_reported")
        reported_avail = show.get("available_seats_reported")
        totals_match = (
            valid_number(reported_cap) and valid_number(reported_avail)
            and cap_sum == reported_cap and avail_sum == reported_avail
        )
        show["seat_data_quality"] = "eligible_unverified" if all_categories_valid and totals_match else "quarantined"
        show["availability_based_occupancy_unverified"] = (
            round((cap_sum - avail_sum) / cap_sum, 6)
            if all_categories_valid and totals_match and cap_sum > 0 else None
        )
        show["unverified_unavailable_count"] = (
            cap_sum - avail_sum if all_categories_valid and totals_match else None
        )
        if show["seat_data_quality"] == "eligible_unverified": eligible_shows += 1
    result["derived_data_policy"] = {
        "raw_observations_preserved": True,
        "invalid_category_rows_quarantined": quarantined,
        "shows_with_complete_consistent_seat_data": eligible_shows,
        "sold_count_verified_available": False,
        "occupancy_note": "Availability-derived ratios are unverified and may include holds; never interpret them as confirmed sold-seat occupancy or gross.",
        "normalization_note": "Projection, experience and presentation fields are conservative classifications; raw District values remain authoritative."
    }
    return result

def main() -> int:
    p=argparse.ArgumentParser()
    p.add_argument("--input", required=True); p.add_argument("--output", required=True)
    a=p.parse_args()
    source=json.loads(Path(a.input).read_text(encoding="utf-8"))
    result=enrich(source); out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"output":str(out),"shows":len(result.get("shows",[])),**result["derived_data_policy"]},ensure_ascii=False))
    return 0
if __name__=="__main__": raise SystemExit(main())
