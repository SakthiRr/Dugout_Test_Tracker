#!/usr/bin/env python3
"""Conservatively preserve BMS and District category evidence in SeatFinder.

The patch refuses to continue if upstream source anchors change. It never infers
category codes from ordering or fuzzy name similarity.
"""
from pathlib import Path
import importlib.util


def module_source(name: str) -> tuple[Path, str]:
    spec = importlib.util.find_spec(name)
    if spec is None or not spec.origin:
        raise SystemExit(f"Could not locate installed {name} provider")
    path = Path(spec.origin)
    return path, path.read_text(encoding="utf-8")


def patch_models() -> None:
    path, source = module_source("seatfinder.models")
    old_seat = '''    is_best: bool = False'''
    new_seat = '''    is_best: bool = False
    provider_area_id: str = ""'''
    if old_seat not in source:
        raise SystemExit("SeatFinder Seat model changed; refusing unsafe patch")
    source = source.replace(old_seat, new_seat, 1)
    old_seat_dict = '''            "area_code": self.area_code,
            "area_name": self.area_name,
            "price": self.price,'''
    new_seat_dict = '''            "area_code": self.area_code,
            "area_name": self.area_name,
            "provider_area_id": self.provider_area_id,
            "price": self.price,'''
    if old_seat_dict not in source:
        raise SystemExit("SeatFinder Seat serialization changed; refusing unsafe patch")
    source = source.replace(old_seat_dict, new_seat_dict, 1)
    old_area = '''class SeatArea:
    code: str
    name: str
    price: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "name": self.name, "price": self.price}'''
    new_area = '''class SeatArea:
    code: str
    name: str
    price: float | None = None
    provider_area_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "name": self.name, "price": self.price,
                "provider_area_id": self.provider_area_id}'''
    if old_area not in source:
        raise SystemExit("SeatFinder SeatArea model changed; refusing unsafe patch")
    source = source.replace(old_area, new_area, 1)
    path.write_text(source, encoding="utf-8")
    print(f"Patched SeatFinder models to preserve provider area IDs in {path}")


def patch_bms() -> None:
    path, source = module_source("seatfinder.providers.bms")
    diagnostic_helpers = r'''
import os as _dugout_os
import json as _dugout_json
from pathlib import Path as _DugoutPath

def _dugout_diag_write(filename: str, record: dict[str, Any]) -> None:
    root = _dugout_os.environ.get("DUGOUT_BMS_DIAGNOSTICS_DIR", "")
    if not root:
        return
    directory = _DugoutPath(root)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    try:
        count = sum(1 for _ in target.open("r", encoding="utf-8")) if target.exists() else 0
    except OSError:
        count = 0
    limit = int(_dugout_os.environ.get("DUGOUT_BMS_DIAGNOSTICS_LIMIT", "100"))
    if count >= limit:
        return
    with target.open("a", encoding="utf-8") as handle:
        handle.write(_dugout_json.dumps(record, ensure_ascii=False, default=str) + "\n")
'''
    status_anchor = "STATUS_MAP = {\n"
    if status_anchor not in source:
        raise SystemExit("BMS status-map anchor changed; refusing diagnostic patch")
    source = source.replace(status_anchor, diagnostic_helpers + "\n" + status_anchor, 1)
    start = source.find("def _categories_for_show(")
    end = source.find("\ndef _format_for_show(", start)
    if start < 0 or end < 0:
        raise SystemExit("SeatFinder BMS category parser changed; refusing unsafe patch")

    replacement = r'''def _categories_for_show(raw_show: dict[str, Any]) -> list[dict[str, Any]]:
    """Preserve raw category evidence and explicit source identifiers."""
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
        code = next((str(found[key]) for key in code_keys if key in found), "")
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
                    "source_data": variable,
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
                    "source_data": category,
                })
    return categories
'''
    source = source[:start] + replacement + source[end:]

    old_area = 'areas[area_id] = SeatArea(code=area_code, name=name, price=None)'
    new_area = 'areas[area_id] = SeatArea(code=area_code, name=name, price=None, provider_area_id=area_id)'
    if old_area not in source:
        raise SystemExit("SeatFinder BMS area construction changed; refusing unsafe patch")
    source = source.replace(old_area, new_area, 1)
    old_seat = '                        area_name=area.name if area else "",'
    new_seat = '                        area_name=area.name if area else "",\n                        provider_area_id=area.provider_area_id if area else area_id,'
    if old_seat not in source:
        raise SystemExit("SeatFinder BMS seat construction changed; refusing unsafe patch")
    source = source.replace(old_seat, new_seat, 1)

    old_area_counts = '''                area_counts=[
                    {
                        "code": "",
                        "label": category.get("label") or "",
                        "price": category.get("price"),
                        "available": None,
                        "total": None,
                        "availability": category.get("availability") or "",
                    }
                    for category in categories
                ],'''
    new_area_counts = '''                area_counts=[
                    {
                        "code": category.get("code") or "",
                        "label": category.get("label") or "",
                        "price": category.get("price"),
                        "available": None,
                        "total": None,
                        "availability": category.get("availability") or "",
                        "source_ids": category.get("source_ids") or {},
                        "source_data": category.get("source_data") or {},
                    }
                    for category in categories
                ],'''
    if old_area_counts not in source:
        raise SystemExit("SeatFinder BMS show category handoff changed; refusing unsafe patch")
    source = source.replace(old_area_counts, new_area_counts, 1)

    old_match = "            matched = _match_show_area(area.name, show.area_counts)"
    new_match = '''            exact_matches = [
                item for item in show.area_counts
                if _normalize(str(item.get("label") or "")) == _normalize(area.name)
            ]
            matched = exact_matches[0] if len(exact_matches) == 1 else None'''
    if old_match not in source:
        raise SystemExit("SeatFinder BMS area matcher changed; refusing unsafe patch")
    source = source.replace(old_match, new_match, 1)

    # Preserve the unmodified provider objects alongside the parsed output.
    old_category_call = "        categories = _categories_for_show(raw_show)\n        prices = ["
    new_category_call = """        categories = _categories_for_show(raw_show)
        _dugout_diag_write("bms_categories.jsonl", {
            "event_code": event_code, "date_code": date_code,
            "venue_code": venue_code, "venue_name": venue_name,
            "session_id": session_id, "raw_show": raw_show,
            "parsed_categories": categories,
        })
        prices = ["""
    if old_category_call not in source:
        raise SystemExit("BMS raw show capture anchor changed; refusing diagnostic patch")
    source = source.replace(old_category_call, new_category_call, 1)

    old_layout_call = "        layout = decode_bms_seat_layout(encoded, self.config.bms_seat_key)\n        return self._parse_layout(show, layout)"
    new_layout_call = """        layout = decode_bms_seat_layout(encoded, self.config.bms_seat_key)
        _dugout_diag_write("bms_seat_layouts.jsonl", {
            "show_id": show.show_id, "venue_id": show.venue_id,
            "venue_name": show.venue_name, "starts_at": show.starts_at,
            "request_fields": fields, "response_payload": payload,
            "decoded_layout": layout,
        })
        return self._parse_layout(show, layout)"""
    if old_layout_call not in source:
        raise SystemExit("BMS raw seat-layout capture anchor changed; refusing diagnostic patch")
    source = source.replace(old_layout_call, new_layout_call, 1)

    path.write_text(source, encoding="utf-8")
    print(f"Patched BMS category evidence and strict matching in {path}")


def patch_district() -> None:
    path, source = module_source("seatfinder.providers.district")
    diagnostic_helpers = r'''
import os as _dugout_os
import json as _dugout_json
from pathlib import Path as _DugoutPath

def _dugout_district_diag(record: dict[str, Any]) -> None:
    root = _dugout_os.environ.get("DUGOUT_BMS_DIAGNOSTICS_DIR", "")
    if not root:
        return
    directory = _DugoutPath(root)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "district_showtime_raw.jsonl"
    try:
        count = sum(1 for _ in target.open("r", encoding="utf-8")) if target.exists() else 0
    except OSError:
        count = 0
    limit = int(_dugout_os.environ.get("DUGOUT_DISTRICT_DIAGNOSTICS_LIMIT", "2000"))
    if count >= limit:
        return
    with target.open("a", encoding="utf-8") as handle:
        handle.write(_dugout_json.dumps(record, ensure_ascii=False, default=str) + "\n")
'''
    anchor = "IST = timezone(timedelta(hours=5, minutes=30))"
    if anchor not in source:
        raise SystemExit("SeatFinder District timezone anchor changed; refusing diagnostic patch")
    if "_dugout_district_diag" not in source:
        source = source.replace(anchor, diagnostic_helpers + "\n" + anchor, 1)
    session_anchor = '''                sid = str(session.get("sid") or "")'''
    session_replacement = '''                sid = str(session.get("sid") or "")
                _dugout_district_diag({
                    "cinema_id": cinema_id,
                    "venue_name": venue_name,
                    "session_id": sid,
                    "raw_showTime": session.get("showTime"),
                    "raw_showTime_type": type(session.get("showTime")).__name__,
                    "parsed_starts_at": _ist_iso(session.get("showTime"), date),
                    "audi": session.get("audi"),
                    "audi_raw": session.get("audi"),
                    "screen_format": session.get("scrnFmt"),
                    "screen_format_raw": session.get("scrnFmt"),
                    "premium_label_raw": session.get("premiumLabel"),
                    "subtitle_raw": session.get("subtitle"),
                    "language_raw": next((session.get(k) for k in ("language", "lang", "langName", "languageName", "audioLanguage", "audio_language", "contentLanguage", "content_language", "movieLanguage", "movie_language", "lngName") if session.get(k) not in (None, "", [], {})), ""),
                    "tags": session.get("tags"),
                    "session_keys": sorted(str(k) for k in session.keys()),
                    "language_candidates": {
                        key: session.get(key)
                        for key in (
                            "language", "lang", "langName", "languageName",
                            "audioLanguage", "audio_language", "subtitleLanguage",
                            "subtitle_language", "contentLanguage", "content_language",
                            "movieLanguage", "movie_language", "lng", "lngName",
                            "subtitle", "mid", "mcd", "sType", "premiumLabel"
                        )
                        if session.get(key) not in (None, "", [], {})
                    },
                })'''
    if session_anchor not in source:
        raise SystemExit("SeatFinder District session-time anchor changed; refusing diagnostic patch")
    if '"raw_showTime"' not in source:
        source = source.replace(session_anchor, session_replacement, 1)
    old = '''                        "total": _int(area.get("sTotal")),
                    }
                    for area in areas'''
    new = '''                        "total": _int(area.get("sTotal")),
                        "source_data": area,
                    }
                    for area in areas'''
    if old in source:
        source = source.replace(old, new, 1)
    elif '"source_data": area' not in source:
        raise SystemExit("SeatFinder District category parser changed; refusing unsafe patch")
    # District's naive showTime values are UTC, not IST. Run #35 confirmed
    # this against the epoch embedded in 86 composite session IDs (86/86 exact
    # matches) and the local-time bucket tags (86/86 match after +05:30).
    # Preserve explicitly timezone-aware values unchanged.
    timezone_patch = r'''
from datetime import datetime as _DugoutDatetime, timezone as _DugoutTimezone

_dugout_original_ist_iso = _ist_iso

def _ist_iso(value, fallback_date=None):
    if isinstance(value, str):
        try:
            raw_dt = _DugoutDatetime.fromisoformat(value.strip())
        except (TypeError, ValueError):
            raw_dt = None
        if raw_dt is not None and raw_dt.tzinfo is None:
            return raw_dt.replace(tzinfo=_DugoutTimezone.utc).astimezone(IST).isoformat()
    return _dugout_original_ist_iso(value, fallback_date)
'''
    if "_dugout_original_ist_iso" not in source:
        source += "\n" + timezone_patch
    path.write_text(source, encoding="utf-8")
    print(f"Patched District UTC-naive showtime conversion and diagnostics in {path}")


patch_models()
patch_bms()
patch_district()
