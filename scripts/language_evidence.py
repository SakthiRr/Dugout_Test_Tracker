"""Persist separate movie-catalogue and actual showtime language evidence."""
import json
import re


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


def normalize_language(value):
    raw = str(value or "").strip()
    key = re.sub(r"[^a-z]", "", raw.casefold())
    return LANGUAGE_ALIASES.get(key, "Unknown")


def _language_values(value):
    if isinstance(value, str):
        values = re.split(r"[,|;/]", value)
    elif isinstance(value, list):
        values = []
        for item in value:
            if isinstance(item, str):
                values.append(item)
            elif isinstance(item, dict):
                label = item.get("name") or item.get("label") or item.get("language")
                if label:
                    values.append(str(label))
    else:
        values = []
    result = {}
    for raw in values:
        normalized = normalize_language(raw)
        if normalized != "Unknown":
            result[normalized] = str(raw).strip()
    return result


def extract_catalogue_languages(payload):
    """Read only explicit movie/event-level language metadata, never show records."""
    data = payload.get("data") if isinstance(payload, dict) else {}
    roots = []
    for parent in (payload, data):
        if not isinstance(parent, dict):
            continue
        for key in ("movie", "event", "movie_details", "event_details"):
            value = parent.get(key)
            if isinstance(value, dict):
                roots.append(value)
    languages = {}
    evidence = []
    for root in roots:
        for key in ("languages", "language"):
            if key in root:
                found = _language_values(root[key])
                for name, raw in found.items():
                    languages[name] = raw
                if found:
                    evidence.append({"field": key, "values": list(found.values())})
    return languages, evidence


def build_language_evidence(show_payload, discovered_shows, seat_shows, collection_complete):
    catalogue, catalogue_evidence = extract_catalogue_languages(show_payload)
    session_languages = {}
    for show in list(discovered_shows or []) + list(seat_shows or []):
        raw = show.get("language") if isinstance(show, dict) else None
        normalized = normalize_language(raw)
        if normalized == "Unknown":
            continue
        entry = session_languages.setdefault(normalized, {"raw_values": set(), "session_ids": set()})
        entry["raw_values"].add(str(raw).strip())
        if show.get("show_id") is not None:
            entry["session_ids"].add(str(show.get("show_id")))
    all_languages = sorted(set(catalogue) | set(session_languages))
    rows = []
    for language in all_languages:
        session = session_languages.get(language, {})
        count = len(session.get("session_ids", set()))
        if count:
            status = "confirmed_sessions"
        elif collection_complete and language in catalogue:
            status = "not_listed_for_city_date"
        else:
            status = "unknown"
        rows.append({
            "language": language,
            "catalogue_listed": language in catalogue,
            "catalogue_raw_values": [catalogue[language]] if language in catalogue else [],
            "showtime_session_count": count,
            "showtime_raw_values": sorted(session.get("raw_values", set())),
            "status": status,
            "evidence": {
                "catalogue_fields": catalogue_evidence,
                "collection_complete": bool(collection_complete),
                "basis": "explicit_show_language_values_and_movie_level_catalogue_fields",
            },
        })
    if not rows:
        rows.append({
            "language": "Unknown", "catalogue_listed": False,
            "catalogue_raw_values": [], "showtime_session_count": 0,
            "showtime_raw_values": [], "status": "unknown",
            "evidence": {"catalogue_fields": catalogue_evidence,
                         "collection_complete": bool(collection_complete),
                         "basis": "no_valid_language_evidence"},
        })
    return rows


def ensure_language_evidence_schema(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS movie_language_evidence (
          run_id TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL,
          movie TEXT NOT NULL, show_date TEXT NOT NULL, language TEXT NOT NULL,
          catalogue_listed INTEGER NOT NULL, catalogue_raw_values TEXT NOT NULL,
          showtime_session_count INTEGER NOT NULL, showtime_raw_values TEXT NOT NULL,
          status TEXT NOT NULL, evidence_json TEXT NOT NULL,
          PRIMARY KEY (run_id, platform, show_date, language)
        )
    """)
    con.commit()


def save_language_evidence(con, run_id, platform, city, movie, show_date, rows):
    for row in rows:
        con.execute("""
          INSERT OR REPLACE INTO movie_language_evidence
          (run_id,platform,city,movie,show_date,language,catalogue_listed,
           catalogue_raw_values,showtime_session_count,showtime_raw_values,status,evidence_json)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (run_id, platform, city, movie, show_date, row["language"],
              int(row["catalogue_listed"]),
              json.dumps(row["catalogue_raw_values"], ensure_ascii=False),
              row["showtime_session_count"],
              json.dumps(row["showtime_raw_values"], ensure_ascii=False),
              row["status"], json.dumps(row["evidence"], ensure_ascii=False)))


def export_language_evidence(con, run_id):
    result = []
    query = """
      SELECT platform,city,movie,show_date,language,catalogue_listed,
             catalogue_raw_values,showtime_session_count,showtime_raw_values,status,evidence_json
      FROM movie_language_evidence WHERE run_id=?
      ORDER BY platform,show_date,language
    """
    for row in con.execute(query, (run_id,)):
        result.append({
            "platform": row[0], "city": row[1], "movie": row[2], "show_date": row[3],
            "language": row[4], "catalogue_listed": bool(row[5]),
            "catalogue_raw_values": json.loads(row[6] or "[]"),
            "showtime_session_count": row[7],
            "showtime_raw_values": json.loads(row[8] or "[]"),
            "status": row[9], "evidence": json.loads(row[10] or "{}"),
        })
    return result
