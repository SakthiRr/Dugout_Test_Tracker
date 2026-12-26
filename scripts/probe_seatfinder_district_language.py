#!/usr/bin/env python3
"""Audit language-bearing fields in SeatFinder's raw District discovery and diagnostics."""
import argparse, json
from pathlib import Path

KEY_TERMS=("language","lang","tag","fmt","format","subtitle")

def walk(obj, path="$"):
    found=[]
    if isinstance(obj, dict):
        for k,v in obj.items():
            p=f"{path}.{k}"
            if any(t in str(k).lower() for t in KEY_TERMS):
                found.append({"path":p,"key":k,"value":v})
            found.extend(walk(v,p))
    elif isinstance(obj,list):
        for i,v in enumerate(obj):
            found.extend(walk(v,f"{path}[{i}]"))
    return found

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",required=True)
    ap.add_argument("--output",required=True)
    a=ap.parse_args()
    root=Path(a.input)
    shows=[]
    sources=[]
    for p in sorted((root/"discovery").glob("*.json")):
        try: payload=json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            sources.append({"file":str(p),"error":str(e)}); continue
        data=payload.get("data") or {}
        for s in data.get("shows") or []:
            sid=str(s.get("show_id") or s.get("id") or "")
            shows.append({"show_id":sid,"source_file":str(p.relative_to(root)),
                          "show_record":s,"language_related_fields":walk(s)})
    diagnostics=root/"diagnostics"/"district_showtime_raw.jsonl"
    diagnostic_records=[]
    if diagnostics.exists():
        for n,line in enumerate(diagnostics.read_text(encoding="utf-8").splitlines(),1):
            try: item=json.loads(line)
            except Exception as e:
                sources.append({"file":str(diagnostics),"line":n,"error":str(e)}); continue
            diagnostic_records.append({
                "line":n,"cinema_id":item.get("cinema_id"),
                "session_id":item.get("session_id"),
                "language_candidates":item.get("language_candidates"),
                "language_related_fields":walk(item)
            })
    language_hits=sum(bool(x["language_related_fields"]) for x in shows)
    result={
      "purpose":"Determine whether SeatFinder's own District discovery/diagnostic outputs expose language fields.",
      "source_files":sources,
      "seatfinder_discovered_show_count":len(shows),
      "discovered_shows_with_language_related_fields":language_hits,
      "discovered_shows_without_language_related_fields":len(shows)-language_hits,
      "diagnostic_record_count":len(diagnostic_records),
      "diagnostic_records_with_language_related_fields":sum(bool(x["language_related_fields"]) for x in diagnostic_records),
      "shows":shows,
      "district_diagnostics":diagnostic_records,
      "interpretation":"A missing field in SeatFinder output means this collector path did not expose it; it does not prove District has no language data. Raw discovery and diagnostic files are retained beside this report."
    }
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("shows","district_diagnostics")},ensure_ascii=False,indent=2))
if __name__=="__main__": main()
