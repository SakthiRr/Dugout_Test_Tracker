#!/usr/bin/env python3
"""Build a provenance-preserving Tamil Nadu cinema/town discovery inventory.

TFAPA's PDF is a historical directory, not a current active-theatre guarantee.
Current BMS/District observations are merged only when supplied as raw showtime
reports; platform IDs remain separate and no cross-platform IDs are guessed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

TFAPA_URL = "https://www.tfapa.com/wp-content/uploads/2020/09/tn-theatre-list.pdf"
DEFAULT_TARGETS = "config/india_collection_targets.json"


def norm(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def fetch_pdf(url: str, destination: Path) -> None:
    request = Request(url, headers={"User-Agent": "Dugout-ReadOnly-Inventory/1.0"})
    with urlopen(request, timeout=60) as response:
        data = response.read()
    if not data.startswith(b"%PDF"):
        raise RuntimeError("TFAPA source did not return a PDF document")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)


def extract_tfapa(pdf_path: Path) -> list[dict]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("Install pdfplumber to parse the TFAPA directory") from exc

    rows: dict[int, dict] = {}
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables() or []:
                for raw in table:
                    cells = [norm(cell) for cell in raw]
                    if len(cells) < 5:
                        continue
                    serial = re.sub(r"[^0-9]", "", cells[0])
                    if not serial.isdigit() or int(serial) <= 0:
                        continue
                    try:
                        screen_count = int(re.sub(r"[^0-9]", "", cells[4]))
                    except ValueError:
                        screen_count = None
                    if not cells[1] or not cells[2] or not cells[3]:
                        continue
                    number = int(serial)
                    rows[number] = {
                        "source_record_id": f"tfapa-2020-{number:04d}",
                        "source": "tfapa_historical_directory_2020",
                        "source_serial": number,
                        # Keep the source's own hierarchy intact: Territory is not
                        # necessarily a provider city, and Area/City may be a locality.
                        "territory_raw": cells[1],
                        "area_or_city_raw": cells[2],
                        "locality_raw": cells[2],
                        "cinema_name_raw": cells[3],
                        "listed_screen_count": screen_count,
                        "active_status": "unverified_historical",
                        "platform_presence": {"bms": "not_checked", "district": "not_checked"},
                    }
    if not rows:
        raise RuntimeError("No theatre rows extracted from TFAPA PDF; refusing to publish an empty inventory")
    return [rows[n] for n in sorted(rows)]


def load_city_seeds(path: Path) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [
        {"city": norm(t.get("city")), "target_id": t.get("target_id"),
         "source": "existing_38_district_market_seeds"}
        for t in doc.get("targets", [])
        if t.get("enabled") and norm(t.get("state")).casefold() == "tamil nadu"
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--targets", default=DEFAULT_TARGETS)
    parser.add_argument("--pdf", default="data/sources/tfapa-tn-theatre-list.pdf")
    parser.add_argument("--output", default="config/tamil_nadu_cinema_inventory.json")
    parser.add_argument("--observations", default=None,
                        help="Optional normalized showtime JSON from a completed discovery run")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    fetch_pdf(TFAPA_URL, pdf_path)
    theatres = extract_tfapa(pdf_path)
    cities = load_city_seeds(Path(args.targets))
    # TFAPA's Area/City column contains localities (e.g. Royapettah,
    # Mount Road, Vadapalani), not verified SeatFinder city names. Never
    # promote these strings into provider-city queries. Only validated/
    # explicitly curated town-level seeds may enter city_seeds.

    platform_observations = []
    if args.observations and Path(args.observations).exists():
        report = json.loads(Path(args.observations).read_text(encoding="utf-8"))
        seen = set()
        for show in report.get("shows", []):
            platform = norm(show.get("platform")).casefold()
            venue_id = norm(show.get("venue_id"))
            venue_name = norm(show.get("venue_name"))
            location = norm(show.get("target_city"))
            if platform not in {"bms", "district"} or not venue_name:
                continue
            dedupe = (platform, venue_id or key(venue_name + location))
            if dedupe in seen:
                continue
            seen.add(dedupe)
            platform_observations.append({
                "platform": platform,
                "platform_venue_id": venue_id or None,
                "venue_name_raw": venue_name,
                "query_city": location,
                "address_raw": None,
                "source": "seatfinder_successful_showtime_response",
                "active_status": "observed_with_showtime",
                "show_id": norm(show.get("show_id")) or None
            })

    inventory = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "state": "Tamil Nadu",
        "sources": [
            {"name": "TFAPA Tamil Nadu Territory Wise Theatrical List",
             "url": TFAPA_URL, "published": "2020-09",
             "use": "Historical candidate directory only; not proof of current operation or platform listing."},
            {"name": "Existing 38 district cinema-market seeds",
             "path": args.targets,
             "use": "Broad district coverage seeds; not a complete theatre-centre inventory."},
            {"name": "BookMyShow Tamil Nadu cinema directory",
             "url": "https://in.bookmyshow.com/tamil-nadu/cinemas",
             "use": "Independent platform directory reference; not fully ingested by this script."},
            {"name": "District cinema listings",
             "url": "https://www.district.in/movies/cinema-near-me",
             "use": "Independent platform directory reference; current venue observations are added from successful showtime responses."}
        ],
        "coverage_warning": "TFAPA records are historical. Do not assume a listed cinema is active; do not assume absent cinemas do not exist. Current BMS and District inventories must be independently merged from authorised platform observations.",
        "summary": {
            "tfapa_historical_records": len(theatres),
            "tfapa_distinct_territories": len({key(x["territory_raw"]) for x in theatres}),
            "tfapa_distinct_area_or_city_labels": len({key(x["area_or_city_raw"]) for x in theatres}),
            "existing_district_city_seeds": len(cities),
            "additional_historical_location_seeds": len(historical_locations),
            "current_platform_venue_observations": len(platform_observations),
            "platform_currentness": "showtime_observations_only" if platform_observations else "not_verified_by_this_build"
        },
        "city_seeds": cities,
        "theatres": theatres,
        "platform_observations": platform_observations
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(inventory["summary"], ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        raise SystemExit(1)
