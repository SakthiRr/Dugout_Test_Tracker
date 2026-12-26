#!/usr/bin/env python3
"""Evidence-only probe for missing BMS/District screening metadata.

This report does not guess metadata or alter tracker calculations. It inventories
candidate JSON paths, distinguishes absent/empty/populated observations, and
highlights District language/format-group and BMS session metadata candidates.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

CANDIDATES = {
    "language": ("language", "lang", "langname", "audiolanguage", "contentlanguage",
                 "movielanguage", "tags", "eventlanguage", "subtitleacronym"),
    "subtitle_language": ("subtitle", "subtitlelanguage", "subtitlelang", "subtitletxt"),
    "projection_format": ("scrnfmt", "screenformat", "format", "dimension", "projection"),
    "cinema_experience": ("premiumlabel", "experience", "screenattribute", "formatlabel"),
    "audio_technology": ("audio", "audiotechnology", "soundformat", "audiodescription"),
    "screen": ("screen", "screenname", "auditorium", "audi"),
    "language_format_groups": ("languageformatgroups", "fmtgrpid", "frmtid", "formatgroup"),
    "session_metadata": ("attributes", "sessionattributes", "inf olabels", "infolabels",
                         "customgesturecta", "bottomsheetdata", "widgets"),
}

def walk(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            yield p, str(k).casefold().replace("_", ""), v
            yield from walk(v, p)
    elif isinstance(obj, list):
        for v in obj[:100]:
            yield from walk(v, path + "[]")

def load(path):
    rows=[]
    if not path.exists():
        return rows, 0
    errors=0
    for n,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        try: rows.append(json.loads(line))
        except Exception: errors += 1
    return rows, errors

def empty(v):
    return v is None or v == "" or v == [] or v == {}

def inspect(provider, rows, getter):
    paths=defaultdict(lambda: {"records":set(), "nonempty":set(), "examples":[]})
    candidate=defaultdict(lambda: {"records":set(), "nonempty":set(), "paths":set(), "examples":[]})
    for i,row in enumerate(rows):
        raw=getter(row)
        if not isinstance(raw,(dict,list)): continue
        seen=set()
        for path,key,value in walk(raw):
            if path not in seen:
                paths[path]["records"].add(i); seen.add(path)
            if not empty(value):
                paths[path]["nonempty"].add(i)
                ex=str(value)
                if len(paths[path]["examples"])<4 and ex not in paths[path]["examples"]:
                    paths[path]["examples"].append(ex[:140])
            for label, keys in CANDIDATES.items():
                if key in keys:
                    c=candidate[label]
                    c["records"].add(i); c["paths"].add(path)
                    if not empty(value):
                        c["nonempty"].add(i)
                        ex=str(value)
                        if len(c["examples"])<5 and ex not in c["examples"]:
                            c["examples"].append(ex[:140])
    summary={}
    for label,item in candidate.items():
        present=len(item["records"]); populated=len(item["nonempty"])
        summary[label]={
            "records_with_candidate":present,
            "records_with_nonempty_candidate":populated,
            "records_total":len(rows),
            "status":("not_observed" if not present else
                      "present_but_empty" if not populated else
                      "mixed_or_ambiguous" if populated < len(rows) else "present"),
            "candidate_paths":sorted(item["paths"]),
            "examples":item["examples"],
        }
    paths_out=[]
    for path,item in sorted(paths.items()):
        paths_out.append({
            "path":path,"records_present":len(item["records"]),
            "records_nonempty":len(item["nonempty"]),
            "records_total":len(rows),"examples":item["examples"]})
    return {"provider":provider,"records":len(rows),"candidate_fields":summary,
            "observed_paths":paths_out}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--diagnostics",default="output/diagnostics")
    ap.add_argument("--output",default="output/metadata_endpoint_probe.json")
    args=ap.parse_args()
    root=Path(args.diagnostics)
    bms,be=load(root/"bms_categories.jsonl")
    district,de=load(root/"district_showtime_raw.jsonl")
    report={
      "report_type":"metadata_endpoint_probe_evidence",
      "warning":"This is a raw-response probe, not proof that a field is semantically correct or available through a separate endpoint. No missing value is inferred.",
      "next_probe_targets":[
        "District movie-page languageFormatGroups/frmtid: enumerate every returned group and fetch each group independently before declaring language coverage.",
        "BMS event/movie variants and per-session attributes: compare event-level language/format labels with show-level session metadata.",
        "Compare showtime metadata with seat-map metadata; keep raw values and source path for every normalized field."
      ],
      "providers":[
        {**inspect("BMS",bms,lambda r:r.get("raw_show") or r),"parse_errors":be},
        {**inspect("District",district,lambda r:r),"parse_errors":de}
      ],
      "coverage":{"bms_records":len(bms),"district_records":len(district),
                  "missing_sources":[p for p,n in (("BMS",len(bms)),("District",len(district))) if not n]}
    }
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report["coverage"],ensure_ascii=False))
    for p in report["providers"]:
        print(f'{p["provider"]}: {p["records"]} records, {p["parse_errors"]} parse errors')
        for name,item in p["candidate_fields"].items():
            print(f'  {name}: {item["status"]} ({item["records_with_nonempty_candidate"]}/{item["records_total"]})')
    print(f"Wrote {out}")

if __name__=="__main__":
    main()
