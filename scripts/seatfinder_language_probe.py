#!/usr/bin/env python3
"""Direct, read-only SeatFinder District showtime/language probe.

No proxy is configured or used. Access-denied responses are recorded, not bypassed.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

DATE = os.getenv("TARGET_DATE", "2026-12-27")
CITY = os.getenv("CITY", "chennai")
OUT = Path("language-project-audit/seatfinder")
OUT.mkdir(parents=True, exist_ok=True)

MOVIES = [
    {"name": "Avengers: Doomsday", "slug": "avengers-doomsday"},
    {"name": "Reality", "slug": "reality"},
]
LANGUAGE_ALIASES = {
    "tamil": "Tamil", "ta": "Tamil", "english": "English", "eng": "English",
    "en": "English", "hindi": "Hindi", "hin": "Hindi", "hi": "Hindi",
    "telugu": "Telugu", "te": "Telugu", "malayalam": "Malayalam", "ml": "Malayalam",
    "kannada": "Kannada", "kn": "Kannada",
}

def normalize_language(value):
    raw = str(value or "").strip()
    key = re.sub(r"[^a-z]", "", raw.casefold())
    return LANGUAGE_ALIASES.get(key, "Unknown")

def main():
    # Explicitly remove proxy settings: this experiment tests the normal runner route.
    env = os.environ.copy()
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy",
                "https_proxy", "all_proxy", "SEATFINDER_PROXY"):
        env.pop(key, None)

    reports = []
    for movie in MOVIES:
        root = OUT / movie["slug"]
        diag = root / "diagnostics"
        discovery = root / "discovery"
        diag.mkdir(parents=True, exist_ok=True)
        discovery.mkdir(parents=True, exist_ok=True)
        env["DUGOUT_BMS_DIAGNOSTICS_DIR"] = str(diag / "provider")
        env["DUGOUT_DISTRICT_DIAGNOSTICS_DIR"] = str(diag / "provider")
        env["DUGOUT_DISTRICT_DIAGNOSTICS_LIMIT"] = "3000"

        cmd = ["seatfinder", "shows", "--city", CITY, "--movie", movie["name"],
               "--date", DATE, "--platform", "district", "--no-cache", "--json"]
        print("RUN:", " ".join(cmd), flush=True)
        try:
            proc = subprocess.run(cmd, text=True, capture_output=True, env=env, timeout=240)
            (root / "stdout.json").write_text(proc.stdout or "", encoding="utf-8")
            (root / "stderr.log").write_text(proc.stderr or "", encoding="utf-8")
            try:
                payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
            except Exception as exc:
                payload = {"json_parse_error": str(exc), "stdout_excerpt": (proc.stdout or "")[:1500]}
            (discovery / "showtimes.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            ok = bool(payload.get("ok")) and proc.returncode == 0
            error_text = ((proc.stderr or "") + " " + json.dumps(payload, ensure_ascii=False)).lower()
            denied = any(x in error_text for x in ("access denied", "http 403", "status code 403", " 403"))
            data = payload.get("data") or {}
            shows = data.get("shows") or []
            raw_path = diag / "provider" / "district_showtime_raw.jsonl"
            raw_records = []
            if raw_path.exists():
                for line in raw_path.read_text(encoding="utf-8").splitlines():
                    try:
                        raw_records.append(json.loads(line))
                    except Exception:
                        pass
            # SeatFinder may emit more than one diagnostic record per session.
            by_session = {}
            for rec in raw_records:
                sid = str(rec.get("session_id") or "")
                if sid:
                    by_session[sid] = rec
            confirmed = []
            unknown = []
            for sid, rec in by_session.items():
                candidates = rec.get("language_candidates") or {}
                raw_lang = rec.get("language_raw") or next(
                    (rec.get(k) for k in ("language", "lang", "langName", "languageName",
                     "audioLanguage", "audio_language", "contentLanguage", "content_language",
                     "movieLanguage", "movie_language", "lngName")
                     if rec.get(k) not in (None, "", [], {})), "")
                normalized = normalize_language(raw_lang)
                row = {
                    "session_id": sid,
                    "cinema_id": rec.get("cinema_id"),
                    "venue_name": rec.get("venue_name"),
                    "starts_at": rec.get("parsed_starts_at") or rec.get("raw_showTime"),
                    "language_raw": raw_lang,
                    "language_normalized": normalized,
                    "subtitle_raw": rec.get("subtitle_raw") or candidates.get("subtitle") or "",
                    "language_candidates": candidates,
                    "session_keys": rec.get("session_keys") or [],
                }
                (confirmed if normalized != "Unknown" else unknown).append(row)
            if denied:
                status = "blocked"
            elif not ok:
                status = "failed"
            elif confirmed:
                status = "completed_with_language_evidence"
            else:
                status = "completed_language_unknown"
            reports.append({
                "movie": movie["name"], "status": status, "return_code": proc.returncode,
                "seatfinder_ok": ok, "show_count": len(shows),
                "diagnostic_records": len(raw_records), "unique_diagnostic_sessions": len(by_session),
                "confirmed_language_sessions": len(confirmed),
                "unknown_language_sessions": len(unknown),
                "confirmed_language_evidence": confirmed,
                "unknown_language_evidence": unknown,
                "error": payload.get("error") or payload.get("message"),
                "access_denied_detected": denied,
                "proxy_variables_removed": True,
                "raw_diagnostics_file": str(raw_path) if raw_path.exists() else None,
            })
        except subprocess.TimeoutExpired:
            reports.append({"movie": movie["name"], "status": "timeout",
                            "error": "SeatFinder showtime discovery exceeded 240 seconds.",
                            "proxy_variables_removed": True})
        except Exception as exc:
            reports.append({"movie": movie["name"], "status": "failed", "error": str(exc),
                            "proxy_variables_removed": True})

    summary = {
        "date": DATE, "city": CITY,
        "scope": "SeatFinder District showtime discovery only; read-only; no seat booking or proxy",
        "language_rule": "Only an explicit recognized show-level language label/code is confirmed. mcd/mid/sType IDs alone are not interpreted as language.",
        "movies": reports,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
