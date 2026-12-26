#!/usr/bin/env python3
"""Standalone District movie-page and language/format group probe."""
import argparse, json, re, requests
from pathlib import Path
from urllib.parse import urlparse, urlunparse, urlencode

BASE = "https://www.district.in"
NEXT = re.compile(r"<script[^>]+id=['\"]__NEXT_DATA__['\"][^>]*>(.*?)</script>", re.I | re.S)
UA = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/150.0.0.0 Mobile Safari/537.36"

def walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values(): yield from walk(v)
    elif isinstance(x, list):
        for v in x: yield from walk(v)

def parse(html):
    m = NEXT.search(html or "")
    if not m: return None
    try: return json.loads(m.group(1))
    except Exception: return None

def groups(data):
    out = {}
    for x in walk(data):
        gid = x.get("fmtGrpId")
        if gid is None or not str(gid).strip(): continue
        out.setdefault(str(gid).strip(), set())
        lang = x.get("language")
        if isinstance(lang, str) and lang.strip(): out[str(gid).strip()].add(lang.strip())
    return [{"fmtGrpId": k, "language_labels": sorted(v)} for k,v in sorted(out.items())]

def sessions(data):
    out = {}
    for x in walk(data):
        if x.get("sid") is None or x.get("showTime") is None: continue
        sid = str(x["sid"]).strip()
        if sid:
            keys = ("sid","showTime","lang","tags","scrnFmt","audi","subtitle","premiumLabel","fmtGrpId")
            out[sid] = {k:x.get(k) for k in keys}
    return list(out.values())

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--movie", required=True)
    p.add_argument("--city", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--movie-url", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--raw-dir", required=True)
    p.add_argument("--timeout", type=int, default=30)
    a=p.parse_args()
    m=re.search(r"/movies/([^/?]+)-movie-tickets(?:-in-[^/?]+)?-MV(\d+)", urlparse(a.movie_url).path, re.I)
    report={"report_type":"district_language_format_group_probe_v3","method":"direct District movie page __NEXT_DATA__ plus one frmtid request per discovered group","query":{"movie":a.movie,"city":a.city,"date":a.date,"movie_url":a.movie_url},"page":{"status":"not_attempted"},"group_discovery":{"status":"not_attempted","groups_found":0,"groups":[]},"group_requests":[],"summary":{"groups_requested":0,"groups_succeeded":0,"session_records":0,"sessions_with_lang":0,"distinct_language_labels":[],"errors":[]}}
    out=Path(a.output); raw=Path(a.raw_dir); out.parent.mkdir(parents=True,exist_ok=True); raw.mkdir(parents=True,exist_ok=True)
    if not m:
        report["page"]["status"]="invalid_movie_url"; report["summary"]["errors"].append("URL must contain District /movies/...-MV<digits> path.")
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2)); raise SystemExit(2)
    base=urlunparse((urlparse(a.movie_url).scheme or "https",urlparse(a.movie_url).netloc or "www.district.in",urlparse(a.movie_url).path,"","",""))
    s=requests.Session(); s.headers.update({"User-Agent":UA,"Accept":"text/html,application/xhtml+xml,application/json","Accept-Language":"en-IN,en;q=0.9"})
    try:
        r=s.get(base,timeout=a.timeout); report["page"]={"status":r.status_code,"url":base,"final_url":r.url}
        (raw/"district_movie_page.html").write_text(r.text,encoding="utf-8")
        data=parse(r.text)
    except requests.RequestException as e:
        data=None; report["page"]={"status":"request_failed","url":base}; report["summary"]["errors"].append(str(e))
    if data is None:
        report["group_discovery"]["status"]="page_unavailable_or_schema_changed"
    else:
        (raw/"district_movie_page_next_data.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        found=groups(data); report["group_discovery"]={"status":"groups_found" if found else "no_fmtGrpId_groups_observed","groups_found":len(found),"groups":found}
        report["summary"]["groups_requested"]=len(found); langs=set()
        for i,g in enumerate(found,1):
            params={"frmtid":g["fmtGrpId"],"fromdate":a.date}
            url=report["page"]["final_url"].split("?",1)[0]+"?"+urlencode(params)
            item={"fmtGrpId":g["fmtGrpId"],"page_language_labels":g["language_labels"],"request_url":url,"http_status":None,"status":"not_attempted","sessions_found":0,"sessions_with_lang":0,"response_language_values":[]}
            try:
                rr=s.get(url,timeout=a.timeout); item["http_status"]=rr.status_code; item["final_url"]=rr.url
                gd=parse(rr.text)
                if gd is None: item["status"]="no_valid_next_data"
                else:
                    (raw/("district_group_%03d.json"%i)).write_text(json.dumps(gd,ensure_ascii=False,indent=2),encoding="utf-8")
                    ss=sessions(gd); vals=sorted({str(x["lang"]).strip() for x in ss if isinstance(x.get("lang"),str) and x["lang"].strip()})
                    item.update({"status":"success","sessions_found":len(ss),"sessions_with_lang":sum(bool(x.get("lang")) for x in ss),"response_language_values":vals,"sessions":ss})
                    report["summary"]["groups_succeeded"]+=1; report["summary"]["session_records"]+=len(ss); report["summary"]["sessions_with_lang"]+=item["sessions_with_lang"]; langs.update(vals)
            except requests.RequestException as e:
                item["status"]="request_failed"; item["error"]=str(e); report["summary"]["errors"].append(str(e))
            report["group_requests"].append(item)
        report["summary"]["distinct_language_labels"]=sorted(langs)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False))
    if report["page"].get("status") != 200: raise SystemExit(1)

if __name__=="__main__": main()
