#!/usr/bin/env python3
"""Safely enrich SeatFinder's BMS category records with explicit source identifiers.

Only copies identifier fields actually present in the provider payload. It never
guesses a category code from a category label or seat-area name.
"""
from pathlib import Path
import importlib.util

spec = importlib.util.find_spec("seatfinder.providers.bms")
if spec is None or not spec.origin:
    raise SystemExit("Could not locate installed SeatFinder BMS provider")
path = Path(spec.origin)
source = path.read_text(encoding="utf-8")
start = source.find("def _categories_for_show(")
end = source.find("\ndef _format_for_show(", start)
if start < 0 or end < 0:
    raise SystemExit("SeatFinder BMS category parser changed; refusing unsafe patch")

replacement = r'''def _categories_for_show(raw_show: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract face values plus explicit category/area identifiers when present."""
    categories: list[dict[str, Any]] = []
    seen: set[tuple[str, float | None, str]] = set()
    identifier_keys = (
        "areaCode", "area_code", "seatTypeCode", "seat_type_code",
        "categoryCode", "category_code", "seatCategoryCode",
        "seat_category_code", "code", "areaId", "area_id",
        "seatTypeId", "seat_type_id", "categoryId", "category_id", "id",
    )
    code_keys = (
        "areaCode", "area_code", "seatTypeCode", "seat_type_code",
        "categoryCode", "category_code", "seatCategoryCode",
        "seat_category_code", "code",
    )

    def identifiers(obj: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        found = {key: obj[key] for key in identifier_keys
                 if obj.get(key) not in (None, "")}
        code = next((str(found[key]) for key in code_keys
                     if key in found), "")
        return code, found

    widgets = (
        ((raw_show.get("customGestureCTA") or {}).get("additionalData") or {})
        .get("bottomSheetData", {})
        .get("widgets", [])
    )
    for widget in widgets:
        variable = widget.get("variableData") or {}
        label = str(variable.get("seatType") or "").strip()
        price = _money(variable.get("seatCost"))
        if label and price is not None:
            code, ids = identifiers(variable)
            if not code:
                code, widget_ids = identifiers(widget)
                ids.update(widget_ids)
            key = (label.casefold(), price, code)
            if key not in seen:
                seen.add(key)
                categories.append({
                    "code": code,
                    "label": label,
                    "price": price,
                    "availability": str(variable.get("seatAvalibility") or ""),
                    "source_ids": ids,
                })

    for category in (raw_show.get("additionalData") or {}).get("categories") or []:
        label = str(category.get("priceDesc") or category.get("label") or "").strip()
        price = _num(category.get("curPrice") or category.get("price"))
        if label:
            code, ids = identifiers(category)
            key = (label.casefold(), price, code)
            if key not in seen:
                seen.add(key)
                categories.append({
                    "code": code,
                    "label": label,
                    "price": price,
                    "availability": str(category.get("availability") or ""),
                    "source_ids": ids,
                })
    return categories
'''
path.write_text(source[:start] + replacement + source[end:], encoding="utf-8")
print(f"Patched BMS category identifier extraction in {path}")
