#!/usr/bin/env python3
"""Fetch one District movie page through a remote Browserless Chromium session.

This runs the browser outside GitHub Actions' network. It does not use SeatFinder.
"""
from __future__ import annotations
import argparse, json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from playwright.sync_api import sync_playwright
from collect_district_pages import extract_page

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
    target = with_date(a.url, a.date)
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "schema_version": 1,
        "collector": "browserless-remote-chromium",
        "network_location": "Browserless managed browser (not GitHub runner)",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "movie": a.movie, "city": a.city, "date": a.date,
        "requested_url": target, "seatfinder_used": False,
        "status": "failed", "http_status": None, "show_count": 0,
        "venue_count": 0, "shows": [], "error": None
    }
    browser = None
    try:
        with sync_playwright() as pw:
            endpoint = "wss://production-sfo.browserless.io?token=" + token
            browser = pw.chromium.connect_over_cdp(endpoint, timeout=45000)
            context = browser.new_context(locale="en-IN", timezone_id="Asia/Kolkata")
            page = context.new_page()
            response = page.goto(target, wait_until="domcontentloaded", timeout=60000)
            result["http_status"] = response.status if response else None
            if response and response.status >= 400:
                raise RuntimeError(f"District page returned HTTP {response.status} via remote browser")
            page.wait_for_selector("script#__NEXT_DATA__", timeout=30000)
            next_data = page.locator("script#__NEXT_DATA__").text_content()
            if not next_data:
                raise RuntimeError("Page loaded but __NEXT_DATA__ was empty")
            html = '<script id="__NEXT_DATA__" type="application/json">' + next_data + '</script>'
            (out / "district_page_payload.html").write_text(html, encoding="utf-8")
            parsed = extract_page(html, a.date)
            result.update({
                "status": "success" if parsed["shows"] else "success_empty",
                "show_count": len(parsed["shows"]),
                "venue_count": len(parsed["venues"]),
                "movie_title_returned": parsed.get("movie_title"),
                "city_returned": parsed.get("city"),
                "venues": parsed["venues"],
                "shows": parsed["shows"]
            })
            (out / "district_parsed.json").write_text(json.dumps(parsed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            context.close()
    except Exception as exc:
        result["error"] = str(exc)[:2000]
    finally:
        if browser:
            try: browser.close()
            except Exception: pass
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "shows"}, ensure_ascii=False))
    return 0 if result["status"] in ("success", "success_empty") else 2

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("FATAL:", exc, file=sys.stderr)
        raise SystemExit(1)
