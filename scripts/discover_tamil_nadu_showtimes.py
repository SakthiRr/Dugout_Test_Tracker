#!/usr/bin/env python3
"""Read-only Tamil Nadu showtime discovery using the pinned SeatFinder CLI.

This deliberately discovers showtimes only. It does not request seat maps, write to
the live snapshot SQLite database, or interpret an empty/failed response as proof
that a cinema has no shows.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(value)).strip("_") or "unknown"


def load_targets(path: str) -> list[dict[str, Any]]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    targets = [
        target for target in document.get("targets", [])
        if target.get("enabled") and
        str(target.get("state", "")).strip().casefold() == "tamil nadu"
    ]
    inventory_path = Path("config/tamil_nadu_cinema_inventory.json")
    if inventory_path.exists():
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        known = {re.sub(r"[^a-z0-9]+", "", str(t.get("city", "")).casefold()) for t in targets}
        for seed in inventory.get("city_seeds", []):
            city = str(seed.get("city", "")).strip()
            normalized = re.sub(r"[^a-z0-9]+", "", city.casefold())
            if not city or normalized in known:
                continue
            targets.append({
                "target_id": seed.get("target_id") or "inventory-" + safe_name(city).casefold(),
                "state": "Tamil Nadu",
                "city": city,
                "aliases": [],
                "enabled": True,
                "inventory_source": seed.get("source", "cinema_inventory"),
            })
            known.add(normalized)
    if not targets:
        raise RuntimeError("No enabled Tamil Nadu city discovery targets were found.")
    return targets


def run_shows(city: str, movie: str, show_date: str, platform: str,
              timeout: int, delay: float) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if delay > 0:
        time.sleep(delay)
    command = [
        "seatfinder", "shows", "--city", city, "--movie", movie,
        "--date", show_date, "--platform", platform, "--no-cache", "--json",
    ]
    print("RUN:", " ".join(command), flush=True)
    try:
        result = subprocess.run(
            command, text=True, capture_output=True, timeout=timeout,
            env=os.environ.copy(), check=False,
        )
    except subprocess.TimeoutExpired as exc:
        def _partial_text(value: str | bytes | None) -> str:
            if value is None:
                return ""
            if isinstance(value, bytes):
                return value.decode("utf-8", errors="replace")
            return value
        partial_stderr = _partial_text(exc.stderr)[-5000:]
        partial_stdout = _partial_text(exc.stdout)[-3000:]
        return None, {
            "returncode": None,
            "error": "collector_timeout",
            "stderr": partial_stderr,
            "stdout_excerpt": partial_stdout,
            "timeout_seconds": timeout,
        }
    payload: dict[str, Any] | None = None
    if result.stdout.strip():
        try:
            parsed = json.loads(result.stdout)
            payload = parsed if isinstance(parsed, dict) else {"data": {"shows": parsed}}
        except json.JSONDecodeError:
            return None, {
                "returncode": result.returncode,
                "error": "invalid_json",
                "stderr": result.stderr[-3000:],
                "stdout_excerpt": result.stdout[:1000],
            }
    if result.returncode != 0 or not payload or not payload.get("ok", False):
        error = (payload or {}).get("error") or result.stderr[-1500:] or "provider_request_failed"
        return payload, {
            "returncode": result.returncode,
            "error": str(error),
            "stderr": result.stderr[-3000:],
        }
    return payload, {"returncode": 0, "stderr": result.stderr[-1500:]}


def dates_from_payload(payload: dict[str, Any]) -> list[str]:
    data = payload.get("data") or {}
    values = data.get("show_dates") or []
    if not values:
        values = [
            show.get("show_date") or show.get("date")
            for show in (data.get("shows") or [])
        ]
    return sorted({str(value) for value in values if value})


def is_unknown_city(error: str) -> bool:
    text = error.casefold()
    # SeatFinder may wrap upstream 403/429 responses in E_NOT_FOUND.
    if re.search(r"\bhttp\s*(?:403|429)\b", text):
        return False
    return "unknown city" in text or "e_not_found" in text or "city not found" in text


def discover(args: argparse.Namespace) -> dict[str, Any]:
    targets = load_targets(args.targets)
    platforms = ["bms", "district"] if args.platforms == "both" else [args.platforms]
    requested_dates = [item.strip() for item in args.dates.split(",") if item.strip()]
    if not requested_dates:
        raise ValueError("At least one date or 'all' is required.")
    if "all" in requested_dates and len(requested_dates) != 1:
        raise ValueError("Use 'all' alone or provide explicit comma-separated dates.")

    root = Path(args.output)
    raw_root = root / "raw"
    raw_root.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "schema_version": 1,
        "workflow": "tamil-nadu-showtime-discovery",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "state": "Tamil Nadu",
        "movie": args.movie,
        "requested_dates": requested_dates,
        "platforms": platforms,
        "target_city_count": len(targets),
        "coverage_note": (
            "Targets are discovery seeds, not a complete theatre or platform-city "
            "inventory. A successful response proves only the shows returned by "
            "that provider for that city/date. Empty, failed, blocked and unsupported "
            "responses are not evidence of zero shows."
        ),
        "totals": {
            "city_platform_attempts": 0, "city_platform_succeeded": 0,
            "city_platform_empty": 0, "city_platform_failed": 0, "dates_succeeded": 0,
            "dates_failed": 0, "show_records": 0, "unique_platform_show_ids": 0,
        },
        "results": [],
        "shows": [],
    }
    seen: set[tuple[str, str]] = set()

    for target in targets:
        city = str(target["city"]).strip()
        candidates = [city] + [
            str(alias).strip() for alias in target.get("aliases", [])
            if str(alias).strip()
        ]
        candidates = list(dict.fromkeys(candidates))
        for platform in platforms:
            report["totals"]["city_platform_attempts"] += 1
            city_result: dict[str, Any] = {
                "target_id": target.get("target_id"),
                "city": city, "platform": platform,
                "status": "failed", "query_city": None,
                "dates_succeeded": 0, "dates_failed": 0,
                "show_count": 0, "errors": [],
            }
            selected_city = None
            discovery_payload = None
            discovery_error = None
            discovery_dates: list[str] = []

            for candidate in candidates:
                first_date = "earliest" if requested_dates == ["all"] else requested_dates[0]
                payload, meta = run_shows(
                    candidate, args.movie, first_date, platform, args.timeout, args.delay
                )
                if payload:
                    raw_path = raw_root / safe_name(city) / platform / "initial.json"
                    raw_path.parent.mkdir(parents=True, exist_ok=True)
                    raw_path.write_text(
                        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                if payload and payload.get("ok", False):
                    selected_city, discovery_payload = candidate, payload
                    break
                discovery_error = meta.get("error", "provider_request_failed")
                city_result["errors"].append({
                    "query_city": candidate, **meta,
                })
                if not is_unknown_city(str(discovery_error)):
                    break

            if not selected_city or not discovery_payload:
                error_text = str(discovery_error).casefold()
                error_details = " ".join(
                    str(item.get("error", "")) + " " + str(item.get("stderr", ""))
                    for item in city_result["errors"]
                ).casefold()
                if "429" in error_details or "rate limit" in error_details or "retry-after" in error_details:
                    error_class = "rate_limited"
                elif "403" in error_details or "blocked" in error_details:
                    error_class = "upstream_blocked"
                elif is_unknown_city(str(discovery_error)):
                    error_class = "unknown_city"
                else:
                    error_class = "provider_or_network_failure"
                city_result["error_class"] = error_class
                city_result["status"] = "failed"
                report["totals"]["city_platform_failed"] += 1
                report["results"].append(city_result)
                continue

            city_result["query_city"] = selected_city
            if requested_dates == ["all"]:
                dates = dates_from_payload(discovery_payload)
                if not dates:
                    city_result["status"] = "succeeded_empty"
                    city_result["error_class"] = "no_dates_returned"
                    city_result["note"] = (
                        "The provider query succeeded but returned no dates. "
                        "This is not proof that the city has no screenings."
                    )
                    report["totals"]["city_platform_succeeded"] += 1
                    report["totals"]["city_platform_empty"] += 1
                    report["results"].append(city_result)
                    continue
            else:
                dates = requested_dates

            for index, show_date in enumerate(dates):
                if index or requested_dates == ["all"]:
                    payload, meta = run_shows(
                        selected_city, args.movie, show_date, platform, args.timeout, args.delay
                    )
                else:
                    payload, meta = discovery_payload, {"returncode": 0, "stderr": ""}
                if not payload or not payload.get("ok", False):
                    city_result["dates_failed"] += 1
                    city_result["errors"].append({
                        "date": show_date, **meta,
                    })
                    continue

                raw_path = raw_root / safe_name(city) / platform / f"{safe_name(show_date)}.json"
                raw_path.parent.mkdir(parents=True, exist_ok=True)
                raw_path.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                city_result["dates_succeeded"] += 1
                shows = (payload.get("data") or {}).get("shows") or []
                for show in shows:
                    show_id = str(show.get("show_id") or "")
                    if not show_id:
                        continue
                    key = (platform, show_id)
                    if key in seen:
                        continue
                    seen.add(key)
                    venue = show.get("venue") or {}
                    record = {
                        "state": "Tamil Nadu",
                        "target_city": city,
                        "query_city": selected_city,
                        "platform": platform,
                        "show_id": show_id,
                        "show_date": show.get("show_date") or show.get("date") or show_date,
                        "starts_at": show.get("starts_at"),
                        "movie": args.movie,
                        "venue_id": venue.get("id") or show.get("venue_id"),
                        "venue_name": venue.get("name") or show.get("venue_name"),
                        "screen": venue.get("screen") or show.get("screen"),
                        "language_raw": show.get("language"),
                        "format_raw": show.get("format"),
                        "source_record": show,
                    }
                    report["shows"].append(record)
                    city_result["show_count"] += 1

            if city_result["dates_succeeded"]:
                report["totals"]["city_platform_succeeded"] += 1
                if city_result["dates_failed"]:
                    city_result["status"] = "partial"
                elif city_result["show_count"]:
                    city_result["status"] = "succeeded"
                else:
                    city_result["status"] = "succeeded_empty"
                    report["totals"]["city_platform_empty"] += 1
                    city_result["note"] = (
                        "Provider queries succeeded but returned no show records. "
                        "This is not proof of zero screenings."
                    )
            else:
                city_result["status"] = "failed"
                city_result["error_class"] = "all_date_queries_failed"
                report["totals"]["city_platform_failed"] += 1
            report["totals"]["dates_succeeded"] += city_result["dates_succeeded"]
            report["totals"]["dates_failed"] += city_result["dates_failed"]
            report["results"].append(city_result)

    report["shows"].sort(key=lambda row: (
        row["show_date"], row["target_city"], row["platform"],
        row["venue_name"] or "", row["starts_at"] or "",
    ))
    report["totals"]["show_records"] = len(report["shows"])
    report["totals"]["unique_platform_show_ids"] = len(seen)
    (root / "tamil_nadu_showtimes.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    summary = {key: value for key, value in report.items() if key != "shows"}
    (root / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["totals"], ensure_ascii=False))
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--movie", required=True)
    parser.add_argument("--dates", default="all")
    parser.add_argument("--platforms", choices=["both", "bms", "district"], default="both")
    parser.add_argument("--targets", default="config/india_collection_targets.json")
    parser.add_argument("--output", default="output/tamil_nadu_showtime_discovery")
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--delay", type=float, default=1.5)
    args = parser.parse_args()
    try:
        report = discover(args)
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        raise SystemExit(1)
    if report["totals"]["city_platform_failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
