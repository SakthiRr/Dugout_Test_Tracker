#!/usr/bin/env python3
"""Audit showtime coverage and collect every SeatFinder-returned seat map."""
import argparse
import difflib
import json
import re
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from language_evidence import (
    build_language_evidence, ensure_language_evidence_schema,
    export_language_evidence, save_language_evidence,
)

DB_SCHEMA = """
PRAGMA journal_mode=DELETE;
CREATE TABLE IF NOT EXISTS collection_runs (
  run_id TEXT PRIMARY KEY, captured_at TEXT NOT NULL, city TEXT, movie TEXT,
  platform TEXT, requested_date TEXT, dates_requested TEXT, shows_returned INTEGER DEFAULT 0,
  maps_with_summary INTEGER DEFAULT 0, warnings_count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS show_snapshots (
  run_id TEXT NOT NULL, show_id TEXT NOT NULL, show_date TEXT NOT NULL,
  platform TEXT, venue_id TEXT, venue_name TEXT, screen TEXT, starts_at TEXT,
  language TEXT, format TEXT, language_raw TEXT, language_normalized TEXT, subtitle_language_raw TEXT, subtitle_language_normalized TEXT, format_raw TEXT,
  projection_format TEXT, cinema_experience TEXT, screen_raw TEXT, presentation_class TEXT, audio_technology TEXT, metadata_evidence_json TEXT,
  min_price REAL, max_price REAL, currency TEXT,
  total INTEGER, available INTEGER, booked INTEGER, unknown INTEGER,
  occupancy_pct REAL, priced_booked_seats INTEGER DEFAULT 0,
  estimated_face_value REAL, missing_booked_prices INTEGER DEFAULT 0,
  PRIMARY KEY (run_id, platform, show_id)
);
CREATE TABLE IF NOT EXISTS seat_snapshots (
  run_id TEXT NOT NULL, platform TEXT NOT NULL, show_id TEXT NOT NULL, seat_key TEXT NOT NULL,
  seat_label TEXT NOT NULL, row_label TEXT, seat_number TEXT, grid_position INTEGER,
  status TEXT, area_code TEXT, area_name TEXT, provider_area_id TEXT, price REAL, seat_type TEXT,
  PRIMARY KEY (run_id, platform, show_id, seat_key)
);
CREATE TABLE IF NOT EXISTS show_category_prices (
  run_id TEXT NOT NULL, platform TEXT NOT NULL, show_id TEXT NOT NULL,
  category_index INTEGER NOT NULL, category_code TEXT, category_name TEXT,
  ticket_price REAL, currency TEXT, available INTEGER, total INTEGER,
  availability TEXT, source_ids TEXT, source_data TEXT,
  PRIMARY KEY (run_id, platform, show_id, category_index)
);
CREATE INDEX IF NOT EXISTS idx_category_show
  ON show_category_prices(run_id, platform, show_id);
CREATE TABLE IF NOT EXISTS seat_movements (
  run_id TEXT NOT NULL, platform TEXT NOT NULL, show_id TEXT NOT NULL, seat_key TEXT NOT NULL,
  seat_label TEXT NOT NULL, previous_status TEXT, current_status TEXT, movement TEXT,
  PRIMARY KEY (run_id, platform, show_id, seat_key)
);
CREATE INDEX IF NOT EXISTS idx_show_date ON show_snapshots(show_date);
CREATE INDEX IF NOT EXISTS idx_show_id ON show_snapshots(platform, show_id);
CREATE INDEX IF NOT EXISTS idx_seat_show ON seat_snapshots(platform, show_id, seat_key);
"""

def migrate_schema(con):
    """Migrate old databases to platform-aware primary keys, preserving history."""
    info = list(con.execute("PRAGMA table_info(show_snapshots)"))
    cols = {r[1] for r in info}
    pk = [r[1] for r in sorted([r for r in info if r[5]], key=lambda x: x[5])]
    seat_info = list(con.execute("PRAGMA table_info(seat_snapshots)"))
    seat_cols = {r[1] for r in seat_info}
    seat_pk = [r[1] for r in sorted([r for r in seat_info if r[5]], key=lambda x: x[5])]
    movement_info = list(con.execute("PRAGMA table_info(seat_movements)"))
    movement_cols = {r[1] for r in movement_info}
    movement_pk = [r[1] for r in sorted([r for r in movement_info if r[5]], key=lambda x: x[5])]
    needs_migration = bool(cols) and (
        "platform" not in cols or pk != ["run_id", "platform", "show_id"]
    )
    needs_migration = needs_migration or (bool(seat_cols) and (
        "platform" not in seat_cols or "seat_key" not in seat_cols or seat_pk != ["run_id", "platform", "show_id", "seat_key"]
    ))
    needs_migration = needs_migration or (bool(movement_cols) and (
        "platform" not in movement_cols or "seat_key" not in movement_cols or movement_pk != ["run_id", "platform", "show_id", "seat_key"]
    ))
    if needs_migration:
        con.executescript("""
          ALTER TABLE show_snapshots RENAME TO show_snapshots_legacy;
          ALTER TABLE seat_snapshots RENAME TO seat_snapshots_legacy;
          ALTER TABLE seat_movements RENAME TO seat_movements_legacy;
        """)
        con.executescript(DB_SCHEMA)
        con.execute("""INSERT OR IGNORE INTO show_snapshots
          (run_id,show_id,show_date,platform,venue_id,venue_name,screen,starts_at,
           language,format,min_price,max_price,currency,total,available,booked,unknown,
           occupancy_pct,priced_booked_seats,estimated_face_value,missing_booked_prices)
          SELECT run_id,show_id,show_date,COALESCE(platform,'unknown'),venue_id,venue_name,
                 screen,starts_at,language,format,min_price,max_price,currency,total,available,
                 booked,unknown,occupancy_pct,priced_booked_seats,estimated_face_value,
                 missing_booked_prices FROM show_snapshots_legacy""")
        con.execute("""INSERT OR IGNORE INTO seat_snapshots
          SELECT ss.run_id,COALESCE(sh.platform,'unknown'),ss.show_id,
                 COALESCE(ss.area_code,'') || char(31) || COALESCE(ss.area_name,'') || char(31) ||
                 COALESCE(ss.row_label,'') || char(31) || COALESCE(ss.seat_number,'') || char(31) || ss.seat_label || char(31),
                 ss.seat_label,ss.row_label,ss.seat_number,NULL,ss.status,ss.area_code,ss.area_name,NULL,ss.price,ss.seat_type
          FROM seat_snapshots_legacy ss LEFT JOIN show_snapshots_legacy sh
            ON sh.run_id=ss.run_id AND sh.show_id=ss.show_id""")
        con.execute("""INSERT OR IGNORE INTO seat_movements
          SELECT sm.run_id,COALESCE(sh.platform,'unknown'),sm.show_id,
                 'legacy' || char(31) || sm.seat_label,sm.seat_label,
                 sm.previous_status,sm.current_status,sm.movement
          FROM seat_movements_legacy sm LEFT JOIN show_snapshots_legacy sh
            ON sh.run_id=sm.run_id AND sh.show_id=sm.show_id""")
        con.executescript("""
          DROP TABLE show_snapshots_legacy;
          DROP TABLE seat_snapshots_legacy;
          DROP TABLE seat_movements_legacy;
        """)
        con.executescript(DB_SCHEMA)
    else:
        con.executescript(DB_SCHEMA)
    show_cols_now = {r[1] for r in con.execute("PRAGMA table_info(show_snapshots)")}
    screening_columns = {
        "language_raw": "TEXT", "language_normalized": "TEXT",
        "subtitle_language_raw": "TEXT", "subtitle_language_normalized": "TEXT",
        "format_raw": "TEXT", "projection_format": "TEXT", "cinema_experience": "TEXT",
        "screen_raw": "TEXT", "presentation_class": "TEXT", "audio_technology": "TEXT",
        "metadata_evidence_json": "TEXT",
    }
    for column, sql_type in screening_columns.items():
        if column not in show_cols_now:
            con.execute(f"ALTER TABLE show_snapshots ADD COLUMN {column} {sql_type}")
    category_cols = {r[1] for r in con.execute("PRAGMA table_info(show_category_prices)")}
    seat_cols_now = {r[1] for r in con.execute("PRAGMA table_info(seat_snapshots)")}
    if "provider_area_id" not in seat_cols_now:
        con.execute("ALTER TABLE seat_snapshots ADD COLUMN provider_area_id TEXT")
    if "source_ids" not in category_cols:
        con.execute("ALTER TABLE show_category_prices ADD COLUMN source_ids TEXT")
    if "source_data" not in category_cols:
        con.execute("ALTER TABLE show_category_prices ADD COLUMN source_data TEXT")
    con.commit()

def call_seatfinder(command, args, date):
    cmd = ["seatfinder", command, "--city", args.city, "--movie", args.movie,
           "--date", date, "--platform", args.platform, "--no-cache", "--json"]
    if command == "seats":
        cmd += ["--detail", "full", "--all"]
    print("RUN:", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, text=True, capture_output=True, env=os.environ.copy())
    if result.stdout:
        try:
            payload = json.loads(result.stdout)
        except Exception as exc:
            print(result.stdout[:2000])
            raise RuntimeError(f"{command} returned invalid JSON for {date}: {exc}")
    else:
        payload = {}
    if result.returncode != 0 or not payload.get("ok"):
        print(result.stderr[-4000:], file=sys.stderr)
        raise RuntimeError(
            f"{command} failed for {date}: exit={result.returncode}; "
            f"error={payload.get('error')}"
        )
    return payload

def build_seat_key(seat):
    """Stable identity for a seat even when labels repeat across seating areas."""
    parts = (
        str(seat.get("provider_area_id") or ""),
        str(seat.get("area_code") or ""),
        str(seat.get("area_name") or ""),
        str(seat.get("row") or ""),
        str(seat.get("number") or ""),
        str(seat.get("label") or ""),
        str(seat.get("grid_position") if seat.get("grid_position") is not None else ""),
    )
    return chr(31).join(parts)


def safe_name(value):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in value)

def warning_key(warning):
    return json.dumps(warning, sort_keys=True, ensure_ascii=False)

def is_expected_warning(warning):
    return warning.get("code") == "DATE_NOT_OPEN"

LANGUAGE_ALIASES = {
    "tamil": "Tamil", "ta": "Tamil",
    "english": "English", "eng": "English", "en": "English",
    "hindi": "Hindi", "hin": "Hindi", "hi": "Hindi",
    "telugu": "Telugu", "te": "Telugu",
    "malayalam": "Malayalam", "ml": "Malayalam",
    "kannada": "Kannada", "kn": "Kannada",
    "marathi": "Marathi", "mr": "Marathi",
    "bengali": "Bengali", "bn": "Bengali",
    "punjabi": "Punjabi", "pa": "Punjabi",
    "gujarati": "Gujarati", "gu": "Gujarati",
    "odia": "Odia", "oriya": "Odia", "or": "Odia",
}

def normalize_language_label(value):
    """Accept only an exact known language label/code; never guess from prose."""
    raw = str(value or "").strip()
    if not raw:
        return "Unknown"
    cleaned = re.sub(r"^subtitle\s*language\s*:?\s*", "", raw, flags=re.I).strip()
    key = re.sub(r"[^a-z]", "", cleaned.casefold())
    return LANGUAGE_ALIASES.get(key, "Unknown")


def normalize_screening_attributes(raw_format, raw_language="", raw_screen="", subtitle_language=""):
    """Normalize independent screening dimensions while retaining raw evidence."""
    raw = str(raw_format or "").strip()
    lang = str(raw_language or "").strip()
    screen = str(raw_screen or "").strip()
    subtitle = str(subtitle_language or "").strip()
    combined = " ".join(x for x in (raw, screen) if x).strip()
    upper = combined.upper()

    projection = "Unknown"
    if re.search(r"\b3\s*D\b", upper):
        projection = "3D"
    elif re.search(r"\b2\s*D\b", upper):
        projection = "2D"

    experience = "Unknown"
    experience_patterns = [
        (r"\bIMAX\b", "IMAX"),
        (r"\bEPIQ\b", "EPIQ"),
        (r"\bINOX\s*INSIGNIA\b|\bINSIGNIA\b", "INOX Insignia"),
        (r"\bP\s*\[?\s*XL\s*\]?|\bPXL\b", "P[XL]"),
        (r"\bINFINITY\s*VISION\b|\bINFVSN\b", "Infinity Vision"),
        (r"\bSCREEN\s*X\b", "ScreenX"),
        (r"\b4\s*DX\b|\b4DX\b", "4DX"),
        (r"\bICE\b", "ICE"),
        (r"\bDOLBY\s*CINEMA\b", "Dolby Cinema"),
    ]
    for pattern, label in experience_patterns:
        if re.search(pattern, upper):
            experience = label
            break

    presentation = "Unknown"
    if re.search(r"\bSTANDARD\b", upper):
        presentation = "Standard"
    elif re.search(r"\bPREMIUM\b", upper):
        presentation = "Premium"

    audio = "Unknown"
    audio_patterns = [
        (r"\bDOLBY\s*ATMOS\b|\bATMOS\b", "Dolby Atmos"),
        (r"\bDTS\s*:?\s*X\b", "DTS:X"),
        (r"\bAURO\s*3D\b", "Auro 3D"),
        (r"\bDOLBY\s*7\.1(?:\.1)?\b", "Dolby 7.1"),
        (r"\bDOLBY\s*5\.1\b", "Dolby 5.1"),
        (r"\bDOLBY\s*2\.1\b", "Dolby 2.1"),
    ]
    for pattern, label in audio_patterns:
        if re.search(pattern, upper):
            audio = label
            break

    return {
        "language_raw": lang,
        "language_normalized": normalize_language_label(lang),
        "subtitle_language_raw": subtitle,
        "subtitle_language_normalized": normalize_language_label(subtitle),
        "format_raw": raw,
        "screen_raw": screen,
        "projection_format": projection,
        "cinema_experience": experience,
        "presentation_class": presentation,
        "audio_technology": audio,
    }


def load_source_metadata(diagnostics_dir):
    """Index provider diagnostics by exact venue/session identity."""
    index = {"bms": {}, "district": {}}
    bms_path = diagnostics_dir / "bms_categories.jsonl"
    if bms_path.exists():
        for line in bms_path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                raw_show = item.get("raw_show") or {}
                widgets = (((raw_show.get("customGestureCTA") or {}).get("additionalData") or {})
                           .get("bottomSheetData") or {}).get("widgets") or []
                format_value = subtitle_value = subtitle_label = ""
                for widget in widgets:
                    variable = widget.get("variableData") or {}
                    if variable.get("format"):
                        format_value = str(variable.get("format") or "")
                    if variable.get("subtitleText") is not None:
                        subtitle_value = str(variable.get("subtitleText") or "").strip()
                    if variable.get("subtitleLang") is not None:
                        subtitle_label = str(variable.get("subtitleLang") or "").strip()
                key = (str(item.get("venue_code") or ""), str(item.get("session_id") or ""))
                index["bms"][key] = {
                    "format_raw": format_value,
                    "subtitle_raw": subtitle_value if subtitle_label else "",
                    "subtitle_label_raw": subtitle_label,
                    "source": "bms_bottom_sheet",
                }
            except (ValueError, TypeError):
                continue
    district_path = diagnostics_dir / "district_showtime_raw.jsonl"
    if district_path.exists():
        for line in district_path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                candidates = item.get("language_candidates") or {}
                key = (str(item.get("cinema_id") or ""), str(item.get("session_id") or ""))
                index["district"][key] = {
                    "screen_format_raw": str(item.get("screen_format_raw") or item.get("screen_format") or ""),
                    "audi_raw": str(item.get("audi_raw") or item.get("audi") or ""),
                    "premium_label_raw": str(item.get("premium_label_raw") or candidates.get("premiumLabel") or ""),
                    "subtitle_raw": str(item.get("subtitle_raw") or candidates.get("subtitle") or ""),
                    "language_raw": str(item.get("language_raw") or candidates.get("language") or ""),
                    "source": "district_session_diagnostic",
                }
            except (ValueError, TypeError):
                continue
    return index


def source_metadata_for_show(show, source_index):
    platform = str(show.get("platform") or "")
    refs = show.get("refs") or {}
    venue = show.get("venue") or {}
    if platform == "bms":
        key = (str(refs.get("venue_code") or venue.get("id") or ""),
               str(refs.get("session_id") or ""))
        return source_index.get("bms", {}).get(key, {})
    if platform == "district":
        key = (str(refs.get("cinema_id") or venue.get("id") or ""),
               str(refs.get("session_id") or ""))
        return source_index.get("district", {}).get(key, {})
    return {}


def normalize_venue(value):
    value = (value or "").lower()
    value = re.sub(r"\b(chennai|formerly|the|cinemas|cinema|multiplex|mall|a/c|rgb|laser|dolby|atmos|4k|3d|2k)\b", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())

def normalize_category_name(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).split())

EXPLICIT_CATEGORY_CODE_KEYS = ("areaCode","area_code","seatTypeCode","seat_type_code","categoryCode","category_code","seatCategoryCode","seat_category_code","code")

def category_match_for_area(area_code, area_name, categories, platform="", show_format=""):
    code=str(area_code or "").strip()
    if code:
        matches=[]
        for c in categories:
            ids=c.get("source_ids") or {}; raw=c.get("source_data") or {}
            codes={str(c.get("code") or "").strip()}
            codes.update(str(ids.get(k) or "").strip() for k in EXPLICIT_CATEGORY_CODE_KEYS)
            codes.update(str(raw.get(k) or "").strip() for k in EXPLICIT_CATEGORY_CODE_KEYS)
            if code in codes: matches.append(c)
        if len(matches)==1: return matches[0],"explicit_area_code"
        if len(matches)>1: return None,"ambiguous_area_code"
    name=normalize_category_name(area_name)
    if name:
        matches=[c for c in categories if name==normalize_category_name(c.get("label") or "")]
        if len(matches)==1: return matches[0],"exact_area_name"
        if len(matches)>1: return None,"ambiguous_area_name"
        # BMS seatType can add the projection marker before or after the
        # seating tier (e.g. 3D EXECUTIVE / DIAMOND 3D), while the encrypted
        # seat layout names the tier alone. Allow only these exact one-token
        # variants, only for a 3D show, and only when the match is unique.
        if platform == "bms" and re.search(r"\b3d\b", show_format or "", re.I):
            format_matches=[
                c for c in categories
                if re.sub(r"\s+3d\s*$", "", normalize_category_name(c.get("label") or "")) == name
                and normalize_category_name(c.get("label") or "").endswith(" 3d")
            ]
            if len(format_matches)==1: return format_matches[0],"bms_3d_suffix_area_name"
            if len(format_matches)>1: return None,"ambiguous_bms_3d_suffix"
            # Some BMS venues put the projection marker before the tier
            # (e.g. "3D EXECUTIVE"), while the seat layout exposes only
            # "EXECUTIVE". Require a 3D show and one exact remainder match.
            prefix_matches=[
                c for c in categories
                if normalize_category_name(c.get("label") or "").startswith("3d ")
                and normalize_category_name(c.get("label") or "")[3:] == name
            ]
            if len(prefix_matches)==1: return prefix_matches[0],"bms_3d_prefix_area_name"
            if len(prefix_matches)>1: return None,"ambiguous_bms_3d_prefix"
    return None,"no_verified_match"

def build_category_reports(con, run_id):
    catalog=[]; mappings=[]; venue_totals={}; by_show={}
    rows=con.execute("""SELECT c.platform,c.show_id,s.venue_id,s.venue_name,s.show_date,s.starts_at,
      c.category_index,c.category_code,c.category_name,c.ticket_price,c.currency,c.available,c.total,
      c.availability,c.source_ids,c.source_data FROM show_category_prices c
      JOIN show_snapshots s ON s.run_id=c.run_id AND s.platform=c.platform AND s.show_id=c.show_id
      WHERE c.run_id=? ORDER BY c.platform,c.show_id,c.category_index""",(run_id,)).fetchall()
    for r in rows:
        platform,sid,vid,vname,day,starts,idx,code,name,price,currency,avail,total,availability,ids,data=r
        cat={"category_index":idx,"code":code or "","label":name or "","price":price,"currency":currency,
             "available":avail,"total":total,"availability":availability,
             "source_ids":json.loads(ids or "{}"),"source_data":json.loads(data or "{}")}
        catalog.append({"platform":platform,"show_id":sid,"venue_id":vid,"venue_name":vname,
                        "show_date":day,"starts_at":starts,**cat})
        by_show.setdefault((platform,sid),[]).append(cat)
    info={(r[0],r[1]):(r[2],r[3],r[4],r[5]) for r in con.execute(
      "SELECT platform,show_id,venue_id,venue_name,show_date,format FROM show_snapshots WHERE run_id=?",(run_id,))}
    seats=con.execute("""SELECT platform,show_id,seat_key,seat_label,status,area_code,area_name,provider_area_id
      FROM seat_snapshots WHERE run_id=? ORDER BY platform,show_id,seat_key""",(run_id,)).fetchall()
    for platform,sid,seat_key,label,status,area_code,area_name,provider_area_id in seats:
        vid,vname,day,show_format=info.get((platform,sid),(None,None,None,""))
        cat,reason=category_match_for_area(
            area_code,area_name,by_show.get((platform,sid),[]),platform,show_format
        )
        valid=bool(cat and isinstance(cat.get("price"),(int,float)) and cat["price"]>0)
        mappings.append({"platform":platform,"show_id":sid,"venue_id":vid,"venue_name":vname,
          "show_date":day,"seat_key":seat_key,"seat_label":label,"seat_status":status,"seat_area_code":area_code,
          "seat_area_name":area_name,"seat_provider_area_id":provider_area_id,
          "mapping_status":"verified" if valid else "unmatched",
          "match_method":reason,"category_code":cat.get("code") if cat else None,
          "category_name":cat.get("label") if cat else None,
          "ticket_face_value":cat.get("price") if valid else None})
        if valid and status=="booked":
            key=(platform,vid,vname)
            x=venue_totals.setdefault(key,{"platform":platform,"venue_id":vid,"venue_name":vname,
              "verified_booked_seats":0,"verified_face_value":0.0})
            x["verified_booked_seats"]+=1; x["verified_face_value"]+=float(cat["price"])
    gross=[]
    for x in venue_totals.values():
        x["verified_face_value"]=round(x["verified_face_value"],2)
        x["basis"]="confirmed_booked_seats_x_verified_category_face_value"
        x["excludes"]=["taxes","GST","convenience_fees","booking_charges"]
        gross.append(x)
    return catalog,mappings,sorted(gross,key=lambda x:(x["platform"],x["venue_name"] or ""))

def build_class_sales_reports(con, run_id):
    """Accept class-level sales only when source counts reconcile to seat statuses."""
    categories = con.execute("""
      SELECT c.platform,c.show_id,c.category_code,c.category_name,c.ticket_price,
             c.available,c.total,c.currency,s.venue_id,s.venue_name,s.show_date,s.starts_at
      FROM show_category_prices c
      JOIN show_snapshots s ON s.run_id=c.run_id AND s.platform=c.platform AND s.show_id=c.show_id
      WHERE c.run_id=? ORDER BY c.platform,c.show_id,c.category_index
    """, (run_id,)).fetchall()
    grouped = {}
    for platform, show_id, code, status, count in con.execute("""
      SELECT platform,show_id,area_code,status,COUNT(*) FROM seat_snapshots
      WHERE run_id=? GROUP BY platform,show_id,area_code,status
    """, (run_id,)):
        grouped.setdefault((platform,show_id,str(code or "")), {})[status] = count
    code_counts = {}
    for row in categories:
        code = str(row[2] or "").strip()
        if code:
            key = (row[0],row[1],code)
            code_counts[key] = code_counts.get(key,0) + 1
    rows, venue_totals = [], {}
    for row in categories:
        platform,show_id,code,name,price,available,total,currency,venue_id,venue_name,day,starts = row
        code = str(code or "").strip()
        area = grouped.get((platform,show_id,code), {}) if code else {}
        reason, sold = "missing_explicit_class_code", None
        if code and code_counts.get((platform,show_id,code),0) != 1:
            reason = "ambiguous_class_code"
        elif not isinstance(price,(int,float)) or price <= 0:
            reason = "invalid_face_value"
        elif not isinstance(total,int) or not isinstance(available,int):
            reason = "source_class_counts_unavailable"
        elif total < 0 or available < 0 or available > total:
            reason = "invalid_source_class_counts"
        elif not area:
            reason = "class_code_not_found_in_seat_map"
        elif any(x not in ("available","booked") for x in area):
            reason = "seat_map_contains_unknown_or_nonstandard_status"
        else:
            source_sold = total - available
            if sum(area.values()) != total:
                reason = "source_total_does_not_match_seat_map"
            elif area.get("available",0) != available:
                reason = "source_available_does_not_match_seat_map"
            elif area.get("booked",0) != source_sold:
                reason = "source_sold_does_not_match_seat_map"
            else:
                reason, sold = "verified_source_class_counts_reconciled", source_sold
                key = (platform,venue_id,venue_name)
                item = venue_totals.setdefault(key,{"platform":platform,"venue_id":venue_id,
                    "venue_name":venue_name,"verified_categories":0,"verified_sold_seats":0,
                    "verified_face_value":0.0})
                item["verified_categories"] += 1
                item["verified_sold_seats"] += sold
                item["verified_face_value"] += sold * float(price)
        rows.append({"platform":platform,"show_id":show_id,"venue_id":venue_id,
            "venue_name":venue_name,"show_date":day,"starts_at":starts,
            "category_code":code,"category_name":name,"ticket_face_value":price,
            "source_total":total,"source_available":available,"source_sold":sold,
            "seat_map_area_seats":sum(area.values()) if area else None,
            "seat_map_available":area.get("available") if area else None,
            "seat_map_booked":area.get("booked") if area else None,"currency":currency,
            "mapping_status":"verified" if sold is not None else "unverified",
            "verification_reason":reason,"gross":round(sold*float(price),2) if sold is not None else None})
    gross = []
    for item in venue_totals.values():
        item["verified_face_value"] = round(item["verified_face_value"],2)
        item["basis"] = "provider_class_sold_count_x_face_value_reconciled_to_seat_map"
        item["excludes"] = ["taxes","GST","convenience_fees","booking_charges"]
        gross.append(item)
    return rows, sorted(gross,key=lambda x:(x["platform"],x["venue_name"] or ""))

def build_platform_breakdown(con, run_id):
    result = {}
    platforms = [r[0] for r in con.execute(
        "SELECT DISTINCT platform FROM show_snapshots WHERE run_id=? ORDER BY platform", (run_id,))]
    for platform in platforms:
        row = con.execute("""
          SELECT COUNT(*), COUNT(DISTINCT venue_id), COUNT(DISTINCT venue_name),
                 COUNT(DISTINCT show_date), COALESCE(SUM(total),0),
                 COALESCE(SUM(available),0), COALESCE(SUM(booked),0),
                 COALESCE(SUM(unknown),0), COALESCE(SUM(estimated_face_value),0),
                 COALESCE(SUM(missing_booked_prices),0)
          FROM show_snapshots WHERE run_id=? AND platform=?
        """, (run_id, platform)).fetchone()
        statuses = {r[0]: r[1] for r in con.execute("""
          SELECT ss.status, COUNT(*) FROM seat_snapshots ss
          JOIN show_snapshots sh ON sh.run_id=ss.run_id AND sh.platform=ss.platform AND sh.show_id=ss.show_id
          WHERE ss.run_id=? AND sh.platform=? GROUP BY ss.status
        """, (run_id, platform))}
        result[platform] = {
            "showtimes": row[0], "source_venue_ids": row[1],
            "venue_names": row[2], "dates_with_shows": row[3],
            "seat_capacity_from_summaries": row[4],
            "available_from_summaries": row[5],
            "confirmed_booked_seats": row[6],
            "unknown_from_summaries": row[7],
            "estimated_face_value_inr": round(row[8], 2),
            "booked_seats_missing_price": row[9],
            "saved_seat_records_by_status": statuses
        }
    return result

def build_venue_alias_candidates(con, run_id):
    bms = [r[0] for r in con.execute(
        "SELECT DISTINCT venue_name FROM show_snapshots WHERE run_id=? AND platform='bms' AND venue_name IS NOT NULL", (run_id,))]
    district = [r[0] for r in con.execute(
        "SELECT DISTINCT venue_name FROM show_snapshots WHERE run_id=? AND platform='district' AND venue_name IS NOT NULL", (run_id,))]
    candidates = []
    for b_name in bms:
        b_norm = normalize_venue(b_name)
        if not b_norm:
            continue
        for d_name in district:
            d_norm = normalize_venue(d_name)
            if not d_norm:
                continue
            score = difflib.SequenceMatcher(None, b_norm, d_norm).ratio()
            if score >= 0.80:
                candidates.append({
                    "bms_venue_name": b_name,
                    "district_venue_name": d_name,
                    "name_similarity": round(score, 3),
                    "status": "candidate_only_manual_confirmation_required"
                })
    return sorted(candidates, key=lambda x: (-x["name_similarity"], x["bms_venue_name"]))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--movie", required=True)
    ap.add_argument("--city", required=True)
    ap.add_argument("--date", default="all")
    ap.add_argument("--platform", default="bms")
    ap.add_argument("--output", default="output")
    ap.add_argument("--database", default="data/tracker.sqlite3")
    args = ap.parse_args()

    out = Path(args.output)
    raw_dir = out / "snapshots"
    discovery_dir = out / "discovery"
    diagnostics_dir = out / "diagnostics"
    raw_dir.mkdir(parents=True, exist_ok=True)
    discovery_dir.mkdir(parents=True, exist_ok=True)
    diagnostics_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path(args.database)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    requested = args.date.strip()
    if requested.lower() == "all":
        discovery = call_seatfinder("shows", args, "earliest")
        (discovery_dir / "available_dates.json").write_text(
            json.dumps(discovery, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        dates = sorted(set(str(x) for x in
                      ((discovery.get("data") or {}).get("show_dates") or []) if x))
        if not dates:
            raise RuntimeError("Showtime discovery returned no dates; no all-date claim is possible.")
    else:
        dates = [requested]

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con = sqlite3.connect(db_path)
    migrate_schema(con)
    ensure_language_evidence_schema(con)
    con.execute("""INSERT OR REPLACE INTO collection_runs
      (run_id,captured_at,city,movie,platform,requested_date,dates_requested)
      VALUES(?,?,?,?,?,?,?)""",
      (run_id,captured_at,args.city,args.movie,args.platform,requested,json.dumps(dates)))

    totals = {"dates_discovered":len(dates),"dates_succeeded":0,"dates_failed":0,
              "showtimes_discovered":0,"shows_returned":0,"maps_with_summary":0,
              "seat_records":0,"booked":0,"available":0,"unknown":0,
              "held":0,"estimated_face_value":0.0,"priced_booked_seats":0,
              "missing_booked_prices":0,"warnings":0}
    date_results = []
    failures = []

    for show_date in dates:
        show_payload = {}
        discovered_shows = []
        shows = []
        result = {"date":show_date,"showtimes_discovered":None,
                  "seat_maps_returned":0,"maps_with_summary":0,
                  "missing_seat_maps":[],"warnings":[],"warning_count":0,"error":None}
        try:
            show_payload = call_seatfinder("shows", args, show_date)
            (discovery_dir / (safe_name(show_date) + ".json")).write_text(
                json.dumps(show_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            discovered_shows = ((show_payload.get("data") or {}).get("shows") or [])
            show_warnings = show_payload.get("warnings") or (show_payload.get("data") or {}).get("warnings") or []
            discovered_ids = {s.get("show_id") for s in discovered_shows if s.get("show_id")}
            result["showtimes_discovered"] = len(discovered_shows)
            totals["showtimes_discovered"] += len(discovered_shows)

            payload = call_seatfinder("seats", args, show_date)
            raw_path = raw_dir / (safe_name(show_date) + ".json")
            raw_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",",":")),
                                encoding="utf-8")
            data = payload.get("data") or {}
            shows = data.get("shows") or []
            returned_ids = {s.get("show_id") for s in shows if s.get("show_id")}
            result["seat_maps_returned"] = len(shows)
            result["missing_seat_maps"] = sorted(discovered_ids - returned_ids)
            result["unmatched_seat_maps"] = sorted(returned_ids - discovered_ids) if discovered_ids else []
            raw_warnings = show_warnings + (payload.get("warnings") or data.get("warnings") or [])
            warnings = list({warning_key(w): w for w in raw_warnings}.values())
            expected_warnings = [w for w in warnings if is_expected_warning(w)]
            actionable_warnings = [w for w in warnings if not is_expected_warning(w)]
            result["warnings"] = warnings
            result["expected_warnings"] = expected_warnings
            result["actionable_warnings"] = actionable_warnings
            result["warning_count"] = len(warnings)
            result["actionable_warning_count"] = len(actionable_warnings)
            totals["shows_returned"] += len(shows)
            totals["warnings"] += len(warnings)
            totals.setdefault("actionable_warnings", 0)
            totals["actionable_warnings"] += len(actionable_warnings)
            source_metadata_index = load_source_metadata(diagnostics_dir)

            for show in shows:
                sid = show.get("show_id")
                if not sid:
                    continue
                sm = show.get("seat_map") or {}
                summary = sm.get("summary") or {}
                by_status = summary.get("by_status") or {}
                valid = all(isinstance(summary.get(k),(int,float))
                            for k in ("total","available","booked"))
                seats = [seat for row in (sm.get("rows") or [])
                         for seat in (row.get("seats") or [])]
                booked_priced = [s for s in seats if s.get("status") == "booked"
                                 and isinstance(s.get("price"),(int,float))]
                booked_missing = [s for s in seats if s.get("status") == "booked"
                                  and not isinstance(s.get("price"),(int,float))]
                face_value = sum(float(s["price"]) for s in booked_priced)
                confirmed_booked = int(by_status.get("booked", 0) or 0)
                held_count = int(by_status.get("held", 0) or 0)
                if valid:
                    result["maps_with_summary"] += 1
                    totals["maps_with_summary"] += 1
                    totals["booked"] += confirmed_booked
                    totals["available"] += int(summary["available"])
                    totals["unknown"] += int(by_status.get("unknown",0) or 0)
                    totals["held"] += int(by_status.get("held",0) or 0)
                totals["seat_records"] += len(seats)
                totals["estimated_face_value"] += face_value
                totals["priced_booked_seats"] += len(booked_priced)
                totals["missing_booked_prices"] += len(booked_missing)

                venue = show.get("venue") or {}
                price = show.get("price") or {}
                source_meta = source_metadata_for_show(show, source_metadata_index)
                platform_name = show.get("platform") or args.platform
                if platform_name == "district":
                    raw_format_parts = [
                        str(show.get("format") or ""),
                        str(source_meta.get("screen_format_raw") or ""),
                        str(source_meta.get("premium_label_raw") or ""),
                    ]
                    raw_screen_value = str(source_meta.get("audi_raw") or venue.get("screen") or "")
                    raw_language_value = str(show.get("language") or source_meta.get("language_raw") or "")
                else:
                    raw_format_parts = [str(show.get("format") or ""), str(source_meta.get("format_raw") or "")]
                    raw_screen_value = str(venue.get("screen") or "")
                    raw_language_value = str(show.get("language") or "")
                raw_format_value = " | ".join(dict.fromkeys(x for x in raw_format_parts if x))
                subtitle_raw_value = str(source_meta.get("subtitle_raw") or "")
                attribute_values = normalize_screening_attributes(
                    raw_format_value, raw_language_value, raw_screen_value, subtitle_raw_value
                )
                metadata_evidence = {
                    "source": source_meta.get("source") or "seatfinder_show_record",
                    "format_raw": raw_format_value,
                    "screen_raw": raw_screen_value,
                    "subtitle_raw": subtitle_raw_value,
                    "subtitle_label_raw": source_meta.get("subtitle_label_raw") or "",
                    "district_premium_label_raw": source_meta.get("premium_label_raw") or "",
                    "district_screen_format_raw": source_meta.get("screen_format_raw") or "",
                    "district_audi_raw": source_meta.get("audi_raw") or "",
                }
                show_day = (show.get("starts_at") or show_date)[:10]
                platform = show.get("platform") or args.platform
                show_occupancy = round(
                    100 * confirmed_booked / (confirmed_booked + int(summary.get("available", 0) or 0)), 2
                ) if confirmed_booked + int(summary.get("available", 0) or 0) else None
                con.execute("""INSERT OR REPLACE INTO show_snapshots
                  (run_id,show_id,show_date,platform,venue_id,venue_name,screen,starts_at,
                   language,format,language_raw,language_normalized,subtitle_language_raw,subtitle_language_normalized,
                   format_raw,projection_format,cinema_experience,screen_raw,presentation_class,audio_technology,
                   metadata_evidence_json,min_price,max_price,currency,total,available,booked,unknown,occupancy_pct,
                   priced_booked_seats,estimated_face_value,missing_booked_prices)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (run_id,sid,show_day,platform_name,venue.get("id"),venue.get("name"),
                   venue.get("screen"),show.get("starts_at"),show.get("language"),
                   show.get("format"),attribute_values["language_raw"],attribute_values["language_normalized"],
                   attribute_values["subtitle_language_raw"],attribute_values["subtitle_language_normalized"],
                   attribute_values["format_raw"],attribute_values["projection_format"],
                   attribute_values["cinema_experience"],attribute_values["screen_raw"],
                   attribute_values["presentation_class"],attribute_values["audio_technology"],
                   json.dumps(metadata_evidence,ensure_ascii=False),
                   price.get("min"),price.get("max"),price.get("currency"),
                   summary.get("total"),summary.get("available"),confirmed_booked,
                   by_status.get("unknown",0),show_occupancy,
                   len(booked_priced),face_value,len(booked_missing)))

                # Preserve provider-reported ticket category face values independently
                # of per-seat prices. Taxes and booking fees are not part of these values.
                for category_index, category in enumerate(show.get("area_counts") or []):
                    con.execute("""INSERT OR REPLACE INTO show_category_prices
                      (run_id,platform,show_id,category_index,category_code,category_name,
                       ticket_price,currency,available,total,availability,source_ids,source_data)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (run_id,platform,sid,category_index,
                       category.get("code"),category.get("label"),
                       category.get("price"),price.get("currency"),
                       category.get("available"),category.get("total"),
                       category.get("availability"),
                       json.dumps(category.get("source_ids") or {},ensure_ascii=False),
                       json.dumps(category.get("source_data") or {},ensure_ascii=False)))

                for seat in seats:
                    label = seat.get("label") or f'{seat.get("row","")}{seat.get("number","")}'
                    status = seat.get("status") or "unknown"
                    seat_key = build_seat_key(seat)
                    previous = con.execute("""SELECT ss.status FROM seat_snapshots ss
                      JOIN collection_runs cr ON cr.run_id=ss.run_id
                      WHERE ss.platform=? AND ss.show_id=? AND ss.seat_key=? AND cr.captured_at < ?
                      ORDER BY cr.captured_at DESC LIMIT 1""",
                      (platform,sid,seat_key,captured_at)).fetchone()
                    movement = None
                    if previous and previous[0] != status:
                        if previous[0] != "booked" and status == "booked":
                            movement = "newly_booked"
                        elif previous[0] == "booked" and status != "booked":
                            movement = "booking_reversed_or_reopened"
                        else:
                            movement = "status_changed"
                    con.execute("""INSERT OR REPLACE INTO seat_snapshots
                      (run_id,platform,show_id,seat_key,seat_label,row_label,seat_number,grid_position,status,area_code,
                       area_name,provider_area_id,price,seat_type) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (run_id,platform,sid,seat_key,label,seat.get("row"),seat.get("number"),
                       seat.get("grid_position"),status,seat.get("area_code"),seat.get("area_name"),
                       seat.get("provider_area_id"),seat.get("price"),seat.get("seat_type")))
                    if movement:
                        con.execute("""INSERT OR REPLACE INTO seat_movements
                          (run_id,platform,show_id,seat_key,seat_label,previous_status,current_status,movement)
                          VALUES(?,?,?,?,?,?,?,?)""",
                          (run_id,platform,sid,seat_key,label,previous[0],status,movement))

            if result["missing_seat_maps"]:
                result["error"] = "Some discovered showtimes did not return seat maps."
            if actionable_warnings and not result["error"]:
                result["error"] = "SeatFinder returned actionable warnings; inspect provider coverage."
            totals["dates_succeeded"] += 1
        except Exception as exc:
            result["error"] = str(exc)
            failures.append({"date":show_date,"error":str(exc)})
            totals["dates_failed"] += 1
            print(f"DATE FAILED: {show_date}: {exc}", file=sys.stderr, flush=True)
        language_platforms = sorted({
            str(item.get("platform") or args.platform)
            for item in (discovered_shows + shows)
            if str(item.get("platform") or args.platform) in ("bms", "district")
        })
        if not language_platforms:
            language_platforms = [p for p in ("bms", "district") if args.platform == "both" or args.platform == p]
        for language_platform in language_platforms:
            platform_discovered = [x for x in discovered_shows if (x.get("platform") or language_platform) == language_platform]
            platform_seats = [x for x in shows if (x.get("platform") or language_platform) == language_platform]
            language_rows = build_language_evidence(
                show_payload, platform_discovered, platform_seats,
                collection_complete=(result["error"] is None and not result["missing_seat_maps"]
                                     and result.get("actionable_warning_count", 0) == 0),
            )
            save_language_evidence(con, run_id, language_platform, args.city, args.movie,
                                    show_date, language_rows)
        con.commit()
        date_results.append(result)
        print("DATE AUDIT:",json.dumps(result,ensure_ascii=False),flush=True)

    con.execute("""UPDATE collection_runs SET shows_returned=?,maps_with_summary=?,
      warnings_count=? WHERE run_id=?""",
      (totals["shows_returned"],totals["maps_with_summary"],totals["warnings"],run_id))
    con.commit()
    movement_counts = {r[0]:r[1] for r in con.execute(
        "SELECT movement,COUNT(*) FROM seat_movements WHERE run_id=? GROUP BY movement",(run_id,))}
    platform_breakdown = build_platform_breakdown(con, run_id)
    venue_alias_candidates = build_venue_alias_candidates(con, run_id)
    db_counts = {
        "runs":con.execute("SELECT COUNT(*) FROM collection_runs").fetchone()[0],
        "show_snapshots":con.execute("SELECT COUNT(*) FROM show_snapshots").fetchone()[0],
        "seat_snapshots":con.execute("SELECT COUNT(*) FROM seat_snapshots").fetchone()[0],
        "seat_movements":con.execute("SELECT COUNT(*) FROM seat_movements").fetchone()[0]
    }
    category_catalog, seat_category_mapping, verified_gross_by_venue = build_category_reports(con, run_id)
    class_sales_reconciliation, class_sales_gross_by_venue = build_class_sales_reports(con, run_id)
    screening_attributes = [
        {
            "platform":r[0], "show_id":r[1], "venue_id":r[2], "venue_name":r[3],
            "screen":r[4], "starts_at":r[5], "language_raw":r[6],
            "language_normalized":r[7], "subtitle_language_raw":r[8],
            "subtitle_language_normalized":r[9], "format_raw":r[10],
            "projection_format":r[11], "cinema_experience":r[12],
            "screen_raw":r[13], "presentation_class":r[14],
            "audio_technology":r[15], "metadata_evidence":json.loads(r[16] or "{}"),
        }
        for r in con.execute("""SELECT platform,show_id,venue_id,venue_name,screen,starts_at,
            language_raw,language_normalized,subtitle_language_raw,subtitle_language_normalized,
            format_raw,projection_format,cinema_experience,screen_raw,presentation_class,
            audio_technology,metadata_evidence_json
            FROM show_snapshots WHERE run_id=? ORDER BY platform,venue_name,starts_at""",(run_id,))
    ]
    language_evidence = export_language_evidence(con, run_id)
    con.close()
    (out/"movie_language_evidence.json").write_text(
        json.dumps(language_evidence, ensure_ascii=False, indent=2)+"\\n", encoding="utf-8"
    )
    (out/"category_catalog.json").write_text(json.dumps(category_catalog,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"seat_category_mapping.json").write_text(json.dumps(seat_category_mapping,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"verified_gross_by_venue.json").write_text(json.dumps(verified_gross_by_venue,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"class_sales_reconciliation.json").write_text(json.dumps(class_sales_reconciliation,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"class_sales_gross_by_venue.json").write_text(json.dumps(class_sales_gross_by_venue,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"screening_attributes.json").write_text(
        json.dumps(screening_attributes,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"
    )

    missing_total = sum(len(x.get("missing_seat_maps",[])) for x in date_results)
    summary = {
        "run_id":run_id,"captured_at":captured_at,
        "query":{"movie":args.movie,"city":args.city,"platform":args.platform},
        "requested_date":requested,"dates_collected":dates,"date_results":date_results,
        "coverage":{"dates_discovered":totals["dates_discovered"],
                    "dates_succeeded":totals["dates_succeeded"],
                    "dates_failed":totals["dates_failed"],
                    "showtimes_discovered":totals["showtimes_discovered"],
                    "seat_maps_returned":totals["shows_returned"],
                    "discovered_shows_without_seat_maps":missing_total,
                    "expected_provider_date_warnings":sum(len(x.get("expected_warnings",[])) for x in date_results),
                    "actionable_warnings":totals.get("actionable_warnings",0),
                    "coverage_complete":totals["dates_failed"] == 0 and missing_total == 0 and totals.get("actionable_warnings",0) == 0},
        **totals,
        "platform_breakdown":platform_breakdown,
        "cross_platform_venue_alias_candidates":venue_alias_candidates,
        "category_catalog_records":len(category_catalog),
        "seat_category_mappings":len(seat_category_mapping),
        "verified_seat_category_mappings":sum(1 for x in seat_category_mapping if x["mapping_status"]=="verified"),
        "verified_gross_by_venue_records":len(verified_gross_by_venue),
        "unmatched_seat_category_mappings":sum(1 for x in seat_category_mapping if x["mapping_status"]!="verified"),
        "gross_methodology":{"method_1":"confirmed booked seats multiplied by uniquely matched positive show-specific category face value","method_2":"provider class sold count multiplied by show-specific face value, accepted only when explicit class code and source total/available counts reconcile exactly to captured seat-map statuses","method_2_is_independent_not_additive":True,"legacy_estimated_face_value_inr":"per-seat price sum only; not verified gross","fees_excluded":["taxes","GST","convenience_fees","booking_charges"]},
        "method_2_verified_class_records":sum(1 for x in class_sales_reconciliation if x["mapping_status"]=="verified"),
        "method_2_unverified_class_records":sum(1 for x in class_sales_reconciliation if x["mapping_status"]!="verified"),
        "method_2_verified_gross_by_venue_records":len(class_sales_gross_by_venue),
        "occupancy_pct":round(100*totals["booked"]/(totals["booked"]+totals["available"]),2)
            if totals["booked"]+totals["available"] else None,
        "estimated_face_value_inr":round(totals["estimated_face_value"],2),
        "seat_movements_this_run":movement_counts,"database_counts":db_counts,
        "failures":failures,"database_path":str(db_path)
    }
    (out/"history_summary.json").write_text(
        json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("HISTORY SUMMARY:",json.dumps(summary,ensure_ascii=False),flush=True)

    if failures or missing_total or totals.get("actionable_warnings",0):
        raise RuntimeError(
            f"Collection incomplete: {len(failures)} date failures; "
            f"{missing_total} discovered showtimes missing seat maps; "
            f"{totals.get('actionable_warnings',0)} actionable warnings. "
            "Partial results were saved for audit."
        )

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}",file=sys.stderr)
        raise
