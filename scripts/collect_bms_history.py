#!/usr/bin/env python3
"""Collect SeatFinder snapshots for one or all discovered dates and persist history."""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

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
  language TEXT, format TEXT, min_price REAL, max_price REAL, currency TEXT,
  total INTEGER, available INTEGER, booked INTEGER, unknown INTEGER,
  occupancy_pct REAL, priced_booked_seats INTEGER DEFAULT 0,
  estimated_face_value REAL, missing_booked_prices INTEGER DEFAULT 0,
  PRIMARY KEY (run_id, show_id)
);
CREATE TABLE IF NOT EXISTS seat_snapshots (
  run_id TEXT NOT NULL, show_id TEXT NOT NULL, seat_label TEXT NOT NULL,
  row_label TEXT, seat_number TEXT, status TEXT, area_code TEXT, area_name TEXT,
  price REAL, seat_type TEXT,
  PRIMARY KEY (run_id, show_id, seat_label)
);
CREATE TABLE IF NOT EXISTS seat_movements (
  run_id TEXT NOT NULL, show_id TEXT NOT NULL, seat_label TEXT NOT NULL,
  previous_status TEXT, current_status TEXT, movement TEXT,
  PRIMARY KEY (run_id, show_id, seat_label)
);
CREATE INDEX IF NOT EXISTS idx_show_date ON show_snapshots(show_date);
CREATE INDEX IF NOT EXISTS idx_show_id ON show_snapshots(show_id);
CREATE INDEX IF NOT EXISTS idx_seat_show ON seat_snapshots(show_id, seat_label);
"""

def run_collector(args, date, detail):
    cmd = ["seatfinder", "seats", "--city", args.city, "--movie", args.movie,
           "--date", date, "--platform", args.platform, "--detail", detail,
           "--no-cache", "--json"]
    if detail == "full":
        cmd += ["--all"]
    print("RUN:", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, text=True, capture_output=True, env=os.environ.copy())
    if result.returncode != 0:
        print(result.stdout[-3000:])
        print(result.stderr[-3000:], file=sys.stderr)
        raise RuntimeError(f"SeatFinder failed for {date}: exit {result.returncode}")
    try:
        payload = json.loads(result.stdout)
    except Exception as exc:
        print(result.stdout[:3000])
        raise RuntimeError(f"Invalid JSON for {date}: {exc}")
    if not payload.get("ok"):
        raise RuntimeError(f"SeatFinder returned ok=false for {date}: {payload.get('error')}")
    return payload

def run_discovery(args):
    """Discover all selling dates without making unnecessary seat-map requests."""
    cmd = ["seatfinder", "shows", "--city", args.city, "--movie", args.movie,
           "--date", "earliest", "--platform", args.platform, "--no-cache", "--json"]
    print("DISCOVER:", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, text=True, capture_output=True, env=os.environ.copy())
    if result.returncode != 0:
        print(result.stdout[-3000:])
        print(result.stderr[-3000:], file=sys.stderr)
        raise RuntimeError(f"SeatFinder showtime discovery failed: exit {result.returncode}")
    try:
        payload = json.loads(result.stdout)
    except Exception as exc:
        print(result.stdout[:3000])
        raise RuntimeError(f"Invalid discovery JSON: {exc}")
    if not payload.get("ok"):
        raise RuntimeError(f"SeatFinder discovery returned ok=false: {payload.get('error')}")
    return payload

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
    raw_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path(args.database)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    requested = args.date.strip()
    if requested.lower() == "all":
        discovery = run_discovery(args)
        dates = (discovery.get("data") or {}).get("show_dates") or []
        dates = sorted(set(str(x) for x in dates if x))
        if not dates:
            raise RuntimeError("Discovery returned no show_dates; refusing to report an all-date collection.")
    else:
        dates = [requested]

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con = sqlite3.connect(db_path)
    con.executescript(DB_SCHEMA)
    con.execute("INSERT OR REPLACE INTO collection_runs(run_id,captured_at,city,movie,platform,requested_date,dates_requested) VALUES(?,?,?,?,?,?,?)",
                (run_id,captured_at,args.city,args.movie,args.platform,requested,json.dumps(dates)))

    totals = {"shows_returned":0,"maps_with_summary":0,"seats":0,"booked":0,
              "available":0,"unknown":0,"estimated_face_value":0.0,
              "priced_booked_seats":0,"missing_booked_prices":0,"warnings":0}
    date_results = []

    for show_date in dates:
        payload = run_collector(args, show_date, "full")
        raw_path = raw_dir / f"{show_date}.json"
        raw_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",",":")), encoding="utf-8")
        data = payload.get("data") or {}
        shows = data.get("shows") or []
        warnings = payload.get("warnings") or data.get("warnings") or []
        date_results.append({"date":show_date,"shows_returned":len(shows),"warnings":len(warnings)})
        totals["shows_returned"] += len(shows)
        totals["warnings"] += len(warnings)

        for show in shows:
            sid = show.get("show_id")
            if not sid:
                continue
            sm = show.get("seat_map") or {}
            summary = sm.get("summary") or {}
            valid = all(isinstance(summary.get(k),(int,float)) for k in ("total","available","booked"))
            by_status = summary.get("by_status") or {}
            seats = [seat for row in (sm.get("rows") or []) for seat in (row.get("seats") or [])]
            booked_priced = [s for s in seats if s.get("status") == "booked" and isinstance(s.get("price"),(int,float))]
            booked_missing = [s for s in seats if s.get("status") == "booked" and not isinstance(s.get("price"),(int,float))]
            face_value = sum(float(s["price"]) for s in booked_priced)
            if valid:
                totals["maps_with_summary"] += 1
                totals["booked"] += int(summary["booked"])
                totals["available"] += int(summary["available"])
                totals["unknown"] += int(by_status.get("unknown",0) or 0)
            totals["seats"] += len(seats)
            totals["estimated_face_value"] += face_value
            totals["priced_booked_seats"] += len(booked_priced)
            totals["missing_booked_prices"] += len(booked_missing)

            venue = show.get("venue") or {}
            price = show.get("price") or {}
            show_day = (show.get("starts_at") or show_date)[:10]
            con.execute("""INSERT OR REPLACE INTO show_snapshots
              (run_id,show_id,show_date,platform,venue_id,venue_name,screen,starts_at,language,format,
               min_price,max_price,currency,total,available,booked,unknown,occupancy_pct,
               priced_booked_seats,estimated_face_value,missing_booked_prices)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (run_id,sid,show_day,show.get("platform"),venue.get("id"),venue.get("name"),venue.get("screen"),
               show.get("starts_at"),show.get("language"),show.get("format"),price.get("min"),price.get("max"),
               price.get("currency"),summary.get("total"),summary.get("available"),summary.get("booked"),
               by_status.get("unknown",0),summary.get("occupancy_pct"),len(booked_priced),face_value,len(booked_missing)))

            for seat in seats:
                label = seat.get("label") or f'{seat.get("row","")}{seat.get("number","")}'
                status = seat.get("status") or "unknown"
                previous = con.execute("""SELECT ss.status FROM seat_snapshots ss
                    JOIN collection_runs cr ON cr.run_id=ss.run_id
                    WHERE ss.show_id=? AND ss.seat_label=? AND cr.captured_at < ?
                    ORDER BY cr.captured_at DESC LIMIT 1""",(sid,label,captured_at)).fetchone()
                movement = None
                if previous:
                    old = previous[0]
                    if old != status:
                        if old != "booked" and status == "booked": movement = "newly_booked"
                        elif old == "booked" and status != "booked": movement = "booking_reversed_or_reopened"
                        else: movement = "status_changed"
                con.execute("""INSERT OR REPLACE INTO seat_snapshots
                    (run_id,show_id,seat_label,row_label,seat_number,status,area_code,area_name,price,seat_type)
                    VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (run_id,sid,label,seat.get("row"),seat.get("number"),status,seat.get("area_code"),
                     seat.get("area_name"),seat.get("price"),seat.get("seat_type")))
                if movement:
                    con.execute("INSERT OR REPLACE INTO seat_movements VALUES(?,?,?,?,?,?)",
                                (run_id,sid,label,previous[0],status,movement))

        con.commit()
        print("DATE RESULT:",json.dumps(date_results[-1]),flush=True)

    con.execute("""UPDATE collection_runs SET shows_returned=?,maps_with_summary=?,warnings_count=? WHERE run_id=?""",
                (totals["shows_returned"],totals["maps_with_summary"],totals["warnings"],run_id))
    con.commit()
    movement_counts = {r[0]:r[1] for r in con.execute("SELECT movement,COUNT(*) FROM seat_movements WHERE run_id=? GROUP BY movement",(run_id,))}
    db_counts = {
        "runs":con.execute("SELECT COUNT(*) FROM collection_runs").fetchone()[0],
        "show_snapshots":con.execute("SELECT COUNT(*) FROM show_snapshots").fetchone()[0],
        "seat_snapshots":con.execute("SELECT COUNT(*) FROM seat_snapshots").fetchone()[0],
        "seat_movements":con.execute("SELECT COUNT(*) FROM seat_movements").fetchone()[0]
    }
    con.close()

    summary = {
        "run_id":run_id,"captured_at":captured_at,"query":{"movie":args.movie,"city":args.city,"platform":args.platform},
        "requested_date":requested,"dates_collected":dates,"date_results":date_results,
        **totals,"occupancy_pct":round(100*totals["booked"]/(totals["booked"]+totals["available"]),2)
            if totals["booked"]+totals["available"] else None,
        "priced_booked_seats":totals["priced_booked_seats"],
        "estimated_face_value_inr":round(totals["estimated_face_value"],2),
        "missing_booked_prices":totals["missing_booked_prices"],
        "seat_movements_this_run":movement_counts,"database_counts":db_counts,
        "database_path":str(db_path)
    }
    (out/"history_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("HISTORY SUMMARY:",json.dumps(summary,ensure_ascii=False),flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}",file=sys.stderr)
        raise
