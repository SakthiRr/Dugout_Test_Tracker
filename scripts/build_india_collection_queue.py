#!/usr/bin/env python3
"""Build a deterministic, resumable-friendly movie/city/date/provider work queue.

This planner does not contact cinema providers and does not alter the live snapshot
workflow. It emits bounded batches so a later authorised collector can process them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any


def load_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path}: top-level JSON value must be an object")
    return value


def build_jobs(registry: dict, targets_doc: dict, dates: list[str],
               platforms: list[str], states: list[str] | None = None) -> list[dict]:
    movies = registry.get("movies", [])
    targets = targets_doc.get("targets", [])
    if not isinstance(movies, list) or not isinstance(targets, list):
        raise ValueError("movies and targets must be arrays")

    clean_dates = sorted(set(dates))
    if clean_dates != ["all"]:
        for item in clean_dates:
            date.fromisoformat(item)

    requested_platforms = sorted(set(platforms))
    clean_platforms = sorted({"bms", "district"} if "both" in requested_platforms else set(requested_platforms))
    clean_states = {str(x).strip().casefold() for x in (states or []) if str(x).strip()}
    allowed = {"bms", "district", "both"}
    if not requested_platforms or set(requested_platforms) - allowed:
        raise ValueError("platforms must contain bms, district, or both")

    jobs = []
    seen_keys = set()
    for movie in movies:
        if not movie.get("enabled", False):
            continue
        title = str(movie.get("title", "")).strip()
        movie_key = str(movie.get("movie_key", "")).strip()
        if not title or not movie_key:
            raise ValueError("enabled movies require movie_key and title")
        provider_ids = movie.get("provider_movie_ids") or {}

        for target in targets:
            if clean_states and str(target.get("state", "")).strip().casefold() not in clean_states:
                continue
            if not target.get("enabled", False):
                continue
            city = str(target.get("city", "")).strip()
            state = str(target.get("state", "")).strip()
            if not city or not state:
                raise ValueError("enabled targets require state and city")

            for show_date in clean_dates:
                for platform in clean_platforms:
                    job = {
                        "movie_key": movie_key,
                        "movie": title,
                        "provider_movie_id": provider_ids.get(platform),
                        "state": state,
                        "city": city,
                        "date": show_date,
                        "platform": platform,
                        "timezone": target.get("timezone", "Asia/Kolkata"),
                    }
                    identity = "|".join(str(job[k] or "") for k in
                                        ("movie_key", "state", "city", "date", "platform"))
                    if identity in seen_keys:
                        continue
                    seen_keys.add(identity)
                    job["job_id"] = hashlib.sha256(identity.encode()).hexdigest()[:16]
                    jobs.append(job)
    return jobs


def chunk_jobs(jobs: list[dict], batch_size: int) -> list[dict]:
    if batch_size < 1:
        raise ValueError("batch-size must be at least 1")
    batches = []
    for offset in range(0, len(jobs), batch_size):
        index = len(batches) + 1
        batch_jobs = jobs[offset:offset + batch_size]
        batches.append({
            "batch": index,
            "job_count": len(batch_jobs),
            "jobs": batch_jobs,
        })
    return batches


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--movies", default="config/movie_registry.json")
    parser.add_argument("--targets", default="config/india_collection_targets.json")
    parser.add_argument("--dates", required=True,
                        help="Comma-separated ISO dates, e.g. 2026-12-28,2026-12-29")
    parser.add_argument("--platforms", default="both")
    parser.add_argument("--states", default="",
                        help="Optional comma-separated state/jurisdiction filter, e.g. Tamil Nadu")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--output", default="output/india_collection_queue.json")
    args = parser.parse_args()

    jobs = build_jobs(load_json(args.movies), load_json(args.targets),
                      [x.strip() for x in args.dates.split(",") if x.strip()],
                      [x.strip().lower() for x in args.platforms.split(",") if x.strip()],
                      [x.strip() for x in args.states.split(",") if x.strip()])
    batches = chunk_jobs(jobs, args.batch_size)
    result = {
        "schema_version": 1,
        "planner": "build_india_collection_queue",
        "job_count": len(jobs),
        "batch_size": args.batch_size,
        "batch_count": len(batches),
        "coverage_note": "Queue includes enabled registry entries and enabled targets matching the optional state filter. The special date value 'all' asks the existing collector to discover every provider-returned date. Queue membership does not prove provider-wide show coverage.",
        "state_filter": [x.strip() for x in args.states.split(",") if x.strip()],
        "batches": batches,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(f"Queued {len(jobs)} jobs in {len(batches)} batches -> {output}")


if __name__ == "__main__":
    main()
