#!/usr/bin/env python3
"""Run SeatFinder's native District showtime discovery for the probe movie set.

Raw JSON is retained per movie. This deliberately uses the normal direct
SeatFinder request path only: no proxy, cookies, or access-control workaround.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

CITY = os.environ.get("CITY", "chennai")
TARGET_DATE = os.environ.get("TARGET_DATE", "2026-12-27")
MOVIES = [
    "Avengers: Doomsday",
    "Reality",
    "King",
    "Dada",
]

def safe_name(value):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_").lower()

def main():
    root = Path("lab-output")
    discovery = root / "discovery"
    logs = root / "request-logs"
    discovery.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    results = []
    for movie in MOVIES:
        name = safe_name(movie)
        cmd = [
            "seatfinder", "shows",
            "--city", CITY,
            "--movie", movie,
            "--date", TARGET_DATE,
            "--platform", "district",
            "--no-cache",
            "--json",
        ]
        print("RUN:", " ".join(cmd), flush=True)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            try:
                payload = json.loads(stdout) if stdout.strip() else {
                    "ok": False, "error": "empty_stdout", "raw_stdout": stdout
                }
            except json.JSONDecodeError as exc:
                payload = {
                    "ok": False, "error": "invalid_json",
                    "parse_error": str(exc), "raw_stdout": stdout,
                }
            (discovery / f"{name}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (logs / f"{name}.stderr.txt").write_text(stderr, encoding="utf-8")
            data = payload.get("data") or {}
            shows = data.get("shows") or []
            result = {
                "movie": movie,
                "command": cmd,
                "returncode": proc.returncode,
                "ok": bool(payload.get("ok")) and proc.returncode == 0,
                "error": payload.get("error"),
                "show_count": len(shows),
                "warnings": payload.get("warnings") or data.get("warnings") or [],
                "raw_file": f"discovery/{name}.json",
                "stderr_file": f"request-logs/{name}.stderr.txt",
            }
        except Exception as exc:
            result = {
                "movie": movie, "command": cmd, "ok": False,
                "error": str(exc), "show_count": 0,
            }
            (discovery / f"{name}.json").write_text(
                json.dumps({"ok": False, "error": str(exc)}, indent=2) + "\n",
                encoding="utf-8",
            )
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)

    report = {
        "city": CITY,
        "target_date": TARGET_DATE,
        "collector": "SeatFinder native District shows command",
        "access_method": "direct SeatFinder request; no proxy or session workaround",
        "movies": results,
        "total_shows_returned": sum(x.get("show_count", 0) for x in results),
        "successful_movie_requests": sum(bool(x.get("ok")) for x in results),
    }
    (root / "seatfinder-request-results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "successful_movie_requests": report["successful_movie_requests"],
        "total_shows_returned": report["total_shows_returned"],
    }, ensure_ascii=False), flush=True)
    # Keep the workflow alive so extraction and artifact upload still run even
    # when District blocks the runner; the report distinguishes failure from zero shows.

if __name__ == "__main__":
    main()
