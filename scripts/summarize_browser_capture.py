#!/usr/bin/env python3
"""Summarise browser captures without treating an access-denied page as API success."""
import argparse, json, re
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--method",required=True); p.add_argument("--html",required=True)
    p.add_argument("--log",required=True); p.add_argument("--output",required=True)
    p.add_argument("--exit-code",type=int,default=0)
    a=p.parse_args()
    html=Path(a.html).read_text(errors="replace") if Path(a.html).exists() else ""
    log=Path(a.log).read_text(errors="replace") if Path(a.log).exists() else ""
    low=(html+"\n"+log).lower()
    denied=any(x in low for x in ("access denied","akamai","request blocked","403 forbidden"))
    next_data=bool(re.search(r'id=["\\']__NEXT_DATA__["\\']',html,re.I))
    status="access_denied" if denied else ("page_loaded_with_next_data" if next_data else ("page_loaded_no_next_data" if html else "no_page_capture"))
    result={"route":a.method,"status":status,"browser_exit_code":a.exit_code,"page_bytes":len(html.encode()),"next_data_present":next_data,"access_denied_marker":denied,"network_log_bytes":len(log.encode()),"note":"Page access is not equivalent to successful showtime or seat-map API access."}
    Path(a.output).parent.mkdir(parents=True,exist_ok=True)
    Path(a.output).write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
if __name__=="__main__": main()
