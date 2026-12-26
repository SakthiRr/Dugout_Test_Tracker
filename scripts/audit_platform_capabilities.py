#!/usr/bin/env python3
"""Build a field-level capability inventory from BMS and District raw diagnostics.

This is an evidence report, not a claim that every discovered field is usable.
It records presence counts, JSON paths, types and bounded examples per provider.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def walk(value, path="$"):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, f"{path}.{key}")
    elif isinstance(value, list):
        yield (path, "array", None)
        for child in value[:5]:
            yield from walk(child, path + "[]")
    else:
        yield (path, type(value).__name__, value)


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            rows.append(json.loads(line))
        except Exception as exc:
            rows.append({"_audit_parse_error": str(exc), "_line": number})
    return rows


def summarize(provider, rows, raw_getter):
    stats = defaultdict(lambda: {"present": 0, "types": Counter(), "examples": []})
    parse_errors = 0
    for row in rows:
        raw = raw_getter(row)
        if not isinstance(raw, (dict, list)):
            continue
        seen = set()
        for path, kind, value in walk(raw):
            item = stats[path]
            if path not in seen:
                item["present"] += 1
                seen.add(path)
            item["types"][kind] += 1
            if value is not None and len(item["examples"]) < 5:
                rendered = str(value)
                if rendered not in item["examples"]:
                    item["examples"].append(rendered[:180])
        parse_errors += bool(row.get("_audit_parse_error"))
    fields = []
    for path, item in sorted(stats.items()):
        fields.append({
            "json_path": path,
            "records_present": item["present"],
            "records_total": len(rows),
            "presence_pct": round(item["present"] * 100 / len(rows), 2) if rows else 0,
            "observed_types": dict(item["types"]),
            "examples": item["examples"],
        })
    return {
        "provider": provider,
        "records": len(rows),
        "parse_errors": parse_errors,
        "fields": fields,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--diagnostics", default="output/diagnostics")
    parser.add_argument("--output", default="output/platform_capability_audit.json")
    args = parser.parse_args()
    root = Path(args.diagnostics)
    bms = read_jsonl(root / "bms_categories.jsonl")
    district = read_jsonl(root / "district_showtime_raw.jsonl")
    report = {
        "report_type": "raw_source_field_inventory",
        "important_note": "Presence means a field appeared in captured raw responses; it does not prove semantic meaning, completeness, or stable availability.",
        "providers": [
            summarize("BMS", bms, lambda row: row.get("raw_show") or row),
            summarize("District", district, lambda row: row),
        ],
        "coverage": {
            "bms_raw_records": len(bms),
            "district_raw_records": len(district),
            "missing_diagnostics": [
                name for name, count in (("BMS", len(bms)), ("District", len(district))) if count == 0
            ],
        },
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["coverage"], ensure_ascii=False))
    for provider in report["providers"]:
        print(f'{provider["provider"]}: {provider["records"]} raw records, {len(provider["fields"])} observed paths, {provider["parse_errors"]} parse errors')
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
