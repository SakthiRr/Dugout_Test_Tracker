#!/usr/bin/env python3
"""Fetch one District movie page through a remote Browserless Chromium session.

This is an isolated proof-of-concept collector. It does not import, invoke,
or modify SeatFinder, live seat snapshots, or any other collection model.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import re

from playwright.sync_api import sync_playwright
from parse_district_remote_payload import parse_payload


def with_city(url: str, city: str) -> str:
    """Ensure a District movie URL is scoped to the requested city."""
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    # District city movie pages use ...-in-<city-slug>-MV<content-id>.
    if re.search(r"-in-[a-z0-9-]+-MV\d+$", path, re.IGNORECASE):
        return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))
    match = re.search(r"(-MV\d+)$", path, re.IGNORECASE)
    if not match:
        raise ValueError("District URL has no trailing movie content ID (-MV...). Supply the exact city-scoped movie URL.")
    city_slug = re.sub(r"[^a-z0-9]+", "-", city.casefold()).strip("-")
    if not city_slug:
        raise ValueError("City name cannot be converted to a District URL slug")
    path = path[:match.start()] + "-in-" + city_slug + match.group(1)
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def with_date(url: str, date: str) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["fromdate"] = date
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--movie", required=True)
    p.add_argument("--city", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--output", default="output/district_remote_browser")
    a = p.parse_args()
    datetime.strptime(a.date, "%Y-%m-%d")
    if not a.url.startswith("https://www.district.in/movies/"):
        raise ValueError("URL must be an exact District movie-page URL")
    token = os.environ.get("BROWSERLESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Missing BROWSERLESS_TOKEN GitHub Actions secret")

    city_scoped_url = with_city(a.url, a.city)
    target = with_date(city_scoped_url, a.date)
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "schema_version": 2,
        "collector": "browserless-remote-chromium",
        "network_location": "Browserless managed browser (not GitHub runner)",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "movie": a.movie,
        "city": a.city,
        "date": a.date,
        "requested_url": target,
        "seatfinder_used": False,
        "other_collection_models_touched": False,
        "status": "failed",
        "http_status": None,
        "show_count": 0,
        "venue_count": 0,
        "shows": [],
        "error": None,
        "payload_diagnostics": {},
    }
    browser = None
    context = None
    try:
        with sync_playwright() as pw:
            endpoint = "wss://production-sfo.browserless.io?token=" + token
            browser = pw.chromium.connect_over_cdp(endpoint, timeout=45000)
            context = browser.new_context(locale="en-IN", timezone_id="Asia/Kolkata")
            page = context.new_page()
            response = page.goto(target, wait_until="domcontentloaded", timeout=60000)
            result["http_status"] = response.status if response else None
            if response and response.status >= 400:
                raise RuntimeError(
                    f"District page returned HTTP {response.status} via remote browser"
                )

            # __NEXT_DATA__ is a hidden script element by design. Wait for it
            # to be attached and populated; never wait for it to become visible.
            page.wait_for_function(
                """() => {
                    const node = document.querySelector('script#__NEXT_DATA__');
                    return !!node && !!node.textContent && node.textContent.trim().length > 0;
                }""",
                timeout=30000,
            )
            next_data = page.locator("script#__NEXT_DATA__").text_content()
            if not next_data:
                raise RuntimeError("Page loaded but __NEXT_DATA__ was empty")

            # Preserve the complete raw Next.js payload for diagnosis and later
            # parser work. The shared District parser is deliberately untouched.
            (out / "district_next_data.json").write_text(
                next_data, encoding="utf-8"
            )
            html = (
                '<script id="__NEXT_DATA__" type="application/json">'
                + next_data
                + "</script>"
            )
            (out / "district_page_payload.html").write_text(html, encoding="utf-8")

            root = json.loads(next_data)
            props = root.get("props") if isinstance(root, dict) else {}
            page_props = props.get("pageProps") if isinstance(props, dict) else {}
            page_props = page_props if isinstance(page_props, dict) else {}
            result["payload_diagnostics"] = {
                "root_keys": list(root.keys()) if isinstance(root, dict) else [],
                "page_props_keys": list(page_props.keys()),
                "page_props_type": page_props.get("type"),
                "page_props_data_type": type(page_props.get("data")).__name__,
                "city_name_in_payload": (page_props.get("data") or {}).get("cityName") if isinstance(page_props.get("data"), dict) else None,
                "city_label_in_payload": (page_props.get("data") or {}).get("cityLabel") if isinstance(page_props.get("data"), dict) else None,
                "movie_title_in_payload": (((page_props.get("data") or {}).get("serverState") or {}).get("movieContents") or {}).get(str((page_props.get("data") or {}).get("contentId") or ""), {}).get("name") if isinstance(page_props.get("data"), dict) else None,
                "movie_session_date_keys": list(((page_props.get("data") or {}).get("serverState") or {}).get("movieSessions") or {}) if isinstance(page_props.get("data"), dict) else [],

            }

            parsed = parse_payload(root, a.date)
            city_returned = parsed.get("city") or ""
            if not city_returned and not parsed.get("venues"):
                result.update({
                    "status": "city_context_missing",
                    "error": "District returned a generic page without city context or cinemas; this is not a verified no-shows result.",
                    "movie_title_returned": parsed.get("movie_title"),
                    "city_returned": city_returned,
                    "venues": [],
                    "shows": [],
                })
            else:
                result.update({
                    "status": "success" if parsed["shows"] else "success_empty",
                    "show_count": len(parsed["shows"]),
                    "venue_count": len(parsed["venues"]),
                    "movie_title_returned": parsed.get("movie_title"),
                    "city_returned": parsed.get("city"),
                    "venues": parsed["venues"],
                    "shows": parsed["shows"],
                })
            (out / "district_parsed.json").write_text(
                json.dumps(parsed, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    except Exception as exc:
        result["error"] = str(exc)[:2000]
    finally:
        if context:
            try:
                context.close()
            except Exception:
                pass
        if browser:
            try:
                browser.close()
            except Exception:
                pass

    (out / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(
        {k: v for k, v in result.items() if k != "shows"},
        ensure_ascii=False,
    ))
    return 0 if result["status"] in ("success", "success_empty") else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("FATAL:", exc, file=sys.stderr)
        raise SystemExit(1)
