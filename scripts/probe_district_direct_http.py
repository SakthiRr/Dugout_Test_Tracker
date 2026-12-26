#!/usr/bin/env python3
"""Direct, no-proxy District page reachability probe; does not authenticate or book."""
import argparse, json, re
from pathlib import Path
from urllib.parse import urlparse
import requests

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--url",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--raw-dir",required=True)
    a=p.parse_args()
    out=Path(a.output); raw=Path(a.raw_dir)
    out.parent.mkdir(parents=True,exist_ok=True); raw.mkdir(parents=True,exist_ok=True)
    report={"route":"direct-district-http","method":"plain HTTPS GET; no proxy, cookies, or credentials","url":a.url,"status":"not_attempted","http_status":None,"final_url":None,"next_data_present":False,"page_bytes":0}
    try:
        r=requests.get(a.url,headers={"User-Agent":"Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36","Accept":"text/html,application/xhtml+xml","Accept-Language":"en-IN,en;q=0.9"},timeout=25)
        report.update({"http_status":r.status_code,"final_url":r.url,"page_bytes":len(r.content),"status":"success" if r.status_code==200 else "blocked_or_http_error"})
        (raw/"district_page.html").write_text(r.text,encoding="utf-8")
        m=re.search(r"<script[^>]+id=['\\"]__NEXT_DATA__['\\"][^>]*>(.*?)</script>",r.text,re.I|re.S)
        report["next_data_present"]=bool(m)
        if m:
            try:
                data=json.loads(m.group(1))
                (raw/"next_data.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
                report["next_data_root_keys"]=list(data)[:80] if isinstance(data,dict) else []
            except Exception:
                report["next_data_parse"]="invalid_json"
    except requests.RequestException as e:
        report.update({"status":"request_failed","error":str(e)})
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))
    if report["status"]!="success": raise SystemExit(1)
if __name__=="__main__": main()
