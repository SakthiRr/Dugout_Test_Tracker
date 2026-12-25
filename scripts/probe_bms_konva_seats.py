#!/usr/bin/env python3
"""Read-only BMS Konva seat-node diagnostic.

Opens one public seat-layout page and records only seat-related attributes exposed
by the page's Konva scene graph. It does not click, select, hold, or book seats.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SEAT_KEYS = {
    "seatId", "seat_id", "rowNumber", "row_number", "displaySeatNumber",
    "display_seat_number", "curPrice", "cur_price", "seatStatus",
    "seat_status", "seatType", "seat_type", "areaCode", "area_code",
    "areaId", "area_id", "areaName", "area_name", "categoryCode",
    "category_code", "categoryName", "category_name",
}

PROBE_JS = r"""
() => {
  const stages = (window.Konva && Array.isArray(window.Konva.stages))
    ? window.Konva.stages : [];
  const picked = [];
  const canvases = Array.from(document.querySelectorAll('canvas')).map(c => ({
    width: c.width, height: c.height,
    clientWidth: c.clientWidth, clientHeight: c.clientHeight
  }));
  const wanted = new Set(%s);
  function extract(value, out, depth=0) {
    if (!value || typeof value !== 'object' || depth > 4) return;
    for (const [key, val] of Object.entries(value)) {
      if (wanted.has(key) && (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean')) {
        out[key] = val;
      } else if (val && typeof val === 'object') {
        extract(val, out, depth + 1);
      }
    }
  }
  function visit(node, stageIndex, path, depth=0) {
    if (!node || depth > 24) return;
    let attrs = {};
    try { attrs = (typeof node.getAttrs === 'function' ? node.getAttrs() : node.attrs) || {}; } catch (_) {}
    const seat = {};
    extract(attrs, seat);
    // Some builds keep the seat record on a node property rather than in attrs.
    for (const key of wanted) {
      try {
        const val = node[key];
        if (seat[key] === undefined && (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean')) seat[key] = val;
      } catch (_) {}
    }
    if (Object.keys(seat).some(k => /seatId|displaySeatNumber|curPrice|seatStatus/i.test(k))) {
      let className = "";
      try { className = node.getClassName ? node.getClassName() : ""; } catch (_) {}
      let nodeName = "";
      try { nodeName = node.name ? node.name() : ""; } catch (_) {}
      picked.push({stage_index: stageIndex, node_path: path, node_class: className, node_name: nodeName, seat});
    }
    let children = [];
    try {
      const c = node.getChildren && node.getChildren();
      children = c && c.toArray ? c.toArray() : (Array.isArray(c) ? c : []);
    } catch (_) {}
    children.forEach((child, i) => visit(child, stageIndex, path + "." + i, depth + 1));
  }
  stages.forEach((stage, i) => visit(stage, i, String(i)));
  return {
    konva_present: !!window.Konva,
    stage_count: stages.length,
    stages: stages.map(s => ({
      width: s.width ? s.width() : null,
      height: s.height ? s.height() : null
    })),
    canvases,
    seat_node_count: picked.length,
    seat_nodes: picked
  };
}
""" % json.dumps(sorted(SEAT_KEYS))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--discovery", default="output/discovery")
    ap.add_argument("--output", default="output/diagnostics/bms_canvas_seats.jsonl")
    ap.add_argument("--summary", default="output/diagnostics/bms_canvas_probe_summary.json")
    ap.add_argument("--max-shows", type=int, default=1)
    ap.add_argument("--timeout-ms", type=int, default=90000)
    args = ap.parse_args()

    discovery_path = Path(args.discovery)
    if discovery_path.is_dir():
        candidates = sorted(discovery_path.glob("*.json"))
        if not candidates:
            raise SystemExit("No discovery JSON found")
        discovery_path = candidates[-1]
    payload = json.loads(discovery_path.read_text(encoding="utf-8"))
    shows = (payload.get("data") or {}).get("shows") or []
    selected = [s for s in shows if s.get("platform") == "bms" and s.get("booking_url")][:args.max_shows]
    if not selected:
        raise SystemExit("No BMS shows with booking_url in discovery")

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    summary = {"discovery_file": str(discovery_path), "shows_attempted": 0, "shows_with_seat_nodes": 0, "results": []}
    proxy = os.environ.get("DUGOUT_BMS_BROWSER_PROXY", "").strip()

    with sync_playwright() as p:
        launch_args = {"headless": True, "args": ["--disable-blink-features=AutomationControlled"]}
        if proxy:
            launch_args["proxy"] = {"server": proxy}
        browser = p.chromium.launch(**launch_args)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            locale="en-IN",
            timezone_id="Asia/Kolkata",
        )
        page = context.new_page()
        for show in selected:
            item = {
                "show_id": show.get("show_id"),
                "venue_id": (show.get("venue") or {}).get("id"),
                "venue_name": (show.get("venue") or {}).get("name"),
                "starts_at": show.get("starts_at"),
                "booking_url": show.get("booking_url"),
            }
            summary["shows_attempted"] += 1
            try:
                response = page.goto(item["booking_url"], wait_until="domcontentloaded", timeout=args.timeout_ms)
                item["http_status"] = response.status if response else None
                # Wait for the actual seat-map runtime, not just the page shell.
                try:
                    page.wait_for_function(
                        "() => !!(window.Konva && Array.isArray(window.Konva.stages) && window.Konva.stages.length)",
                        timeout=60000,
                    )
                except Exception:
                    pass
                result = page.evaluate(PROBE_JS)
                item.update(result)
                if result.get("seat_node_count", 0):
                    summary["shows_with_seat_nodes"] += 1
                # Do not save page HTML, cookies, local storage, or unrelated app state.
            except Exception as exc:
                item["probe_error"] = f"{type(exc).__name__}: {exc}"[:1200]
            summary["results"].append({k: v for k, v in item.items() if k != "seat_nodes"})
            if item.get("seat_nodes"):
                with out.open("a", encoding="utf-8") as f:
                    for seat in item["seat_nodes"]:
                        record = {
                            "show_id": item.get("show_id"),
                            "venue_id": item.get("venue_id"),
                            "venue_name": item.get("venue_name"),
                            "starts_at": item.get("starts_at"),
                            **seat,
                        }
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        context.close()
        browser.close()

    Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
    Path(args.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    if summary["shows_with_seat_nodes"] == 0:
        print("No Konva seat nodes captured; inspect summary for browser/page failure.", file=sys.stderr)


if __name__ == "__main__":
    main()
