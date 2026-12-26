#!/usr/bin/env python3
"""Create an evidence index for the isolated District route lab."""
import argparse,json
from pathlib import Path

def load_json(p):
    try:return json.loads(p.read_text())
    except Exception:return None

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',required=True);ap.add_argument('--output',required=True);ap.add_argument('--markdown',required=True);a=ap.parse_args()
    root=Path(a.root); routes=[]
    for p in root.rglob('route_status.json'):
        x=load_json(p) or {}; routes.append({"artifact_path":str(p.relative_to(root)),**x})
    for p in root.rglob('district_groups.json'):
        x=load_json(p) or {}; routes.append({"artifact_path":str(p.relative_to(root)),"route":"district_fmtGrpId","status":x.get("group_discovery",{}).get("status"),"groups_found":x.get("group_discovery",{}).get("groups_found"),"groups_succeeded":x.get("summary",{}).get("groups_succeeded"),"session_records":x.get("summary",{}).get("session_records"),"languages":x.get("summary",{}).get("distinct_language_labels")})
    base=root/'district-lab-seatfinder-warp'
    if base.exists() and not any(x.get("route")=="SeatFinder+WARP" for x in routes):
        routes.append({"artifact_path":"district-lab-seatfinder-warp","route":"SeatFinder+WARP","status":"artifact_present_review_raw_collector_outputs"})
    result={"report":"district_route_lab_comparison","routes":routes,"limitations":["Page access is not API access.","WARP must be verified; no direct fallback is used.","MCP and Android checks are outside GitHub Actions and are documented as separate tests.","This experiment does not calculate gross or modify production data."]}
    Path(a.output).parent.mkdir(parents=True,exist_ok=True);Path(a.output).write_text(json.dumps(result,indent=2))
    lines=["# District Route Lab - comparison","", "| Route | Status / evidence |","|---|---|"]
    for x in routes: lines.append(f"| {x.get('route',x.get('artifact_path'))} | {x.get('status','inspect artifact')} |")
    lines += ["","## Limitations"]+["- "+x for x in result["limitations"]]
    Path(a.markdown).write_text("\n".join(lines)+"\n")
if __name__=='__main__':main()
