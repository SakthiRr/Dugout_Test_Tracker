#!/usr/bin/env python3
"""Execute the bounded India queue through the existing live collector.

Dry-run is the default. Live execution uses a direct network route only; this
adapter deliberately does not configure proxies, tunnels, cookies, or retries
around provider access controls.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def load_queue(path: str | Path) -> dict:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("batches"), list):
        raise ValueError("Queue file must contain a batches array")
    return value


def flatten_jobs(queue: dict, max_jobs: int | None = None) -> list[dict]:
    jobs = []
    seen = set()
    for batch in queue["batches"]:
        for job in batch.get("jobs", []):
            required = ("job_id", "movie", "city", "date", "platform")
            if any(not str(job.get(key, "")).strip() for key in required):
                raise ValueError("Every queue job requires job_id, movie, city, date and platform")
            if job["platform"] not in {"bms", "district", "both"}:
                raise ValueError(f"Unsupported platform: {job['platform']}")
            if job["job_id"] in seen:
                raise ValueError(f"Duplicate job_id: {job['job_id']}")
            seen.add(job["job_id"])
            jobs.append(job)
    if max_jobs is not None:
        if max_jobs < 1:
            raise ValueError("max-jobs must be at least 1")
        jobs = jobs[:max_jobs]
    return jobs


def collector_command(job: dict, collector: str, output_root: str,
                      database: str) -> list[str]:
    job_output = Path(output_root) / str(job["job_id"])
    return [
        sys.executable, collector,
        "--movie", str(job["movie"]),
        "--city", str(job["city"]),
        "--date", str(job["date"]),
        "--platform", str(job["platform"]),
        "--output", str(job_output),
        "--database", database,
    ]


def run_queue(queue: dict, collector: str, output_root: str, database: str,
              execute: bool, max_jobs: int | None = None) -> dict:
    jobs = flatten_jobs(queue, max_jobs=max_jobs)
    if execute and not jobs:
        raise ValueError("Refusing live execution: the queue contains zero enabled jobs")
    results = []
    env = os.environ.copy()
    # Keep the adapter on a normal direct route. Do not inherit proxy/tunnel
    # settings from a runner environment to work around provider responses.
    for key in list(env):
        if key.lower() in {"http_proxy", "https_proxy", "all_proxy", "seatfinder_proxy"}:
            env.pop(key, None)

    for job in jobs:
        command = collector_command(job, collector, output_root, database)
        record = {"job_id": job["job_id"], "movie": job["movie"],
                  "city": job["city"], "date": job["date"],
                  "platform": job["platform"], "command": command}
        if execute:
            completed = subprocess.run(command, env=env, check=False)
            record["returncode"] = completed.returncode
            record["status"] = "succeeded" if completed.returncode == 0 else "failed"
        else:
            record["status"] = "planned"
        results.append(record)

    return {
        "schema_version": 1,
        "mode": "execute" if execute else "dry_run",
        "queue_job_count": int(queue.get("job_count", len(jobs))),
        "selected_job_count": len(jobs),
        "completed_count": sum(x["status"] == "succeeded" for x in results),
        "failed_count": sum(x["status"] == "failed" for x in results),
        "planned_count": sum(x["status"] == "planned" for x in results),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", required=True)
    parser.add_argument("--collector", default="scripts/collect_bms_history.py")
    parser.add_argument("--output-root", default="output/india_jobs")
    parser.add_argument("--database", default="data/tracker.sqlite3")
    parser.add_argument("--max-jobs", type=int)
    parser.add_argument("--execute", action="store_true",
                        help="Actually invoke the existing collector; default is dry-run")
    parser.add_argument("--report", default="output/india_queue_execution.json")
    args = parser.parse_args()

    queue = load_queue(args.queue)
    report = run_queue(queue, args.collector, args.output_root, args.database,
                       args.execute, args.max_jobs)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"},
                     ensure_ascii=False))
    if report["failed_count"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
