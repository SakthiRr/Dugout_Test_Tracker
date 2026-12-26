#!/usr/bin/env python3
"""Direct, evidence-preserving District language/format-group probe."""
import argparse, json, os, re
from pathlib import Path
from urllib.parse import urlencode
import requests

BASE = "https://www.district.in"
NEXT_DATA_RE = re.compile(r'<script[^>]+id=["\\']__NEXT_DATA__["\\'][^>]*>(.*?)</script>', re.I | re.S)
UA = ("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/150.0.0.0 Mobile Safari/537.36")

def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values(): yield from walk(child)
    elif isinstance(value, list):
        for child in value: yield from walk(child)

def parse_next_data(html):
    m = NEXT_DATA_RE.search(html or "")
    if not m: return None
    try: return json.loads(m.group(1))
    except json.JSONDecodeError: return None

def parse_groups(data):
    groups = {}
    for item in walk(data):
        gid = item.get("fmtGrpId")
        if gid is None or not str(gid).strip(): continue
        gid = str(gid).strip()
        groups.setdefault(gid, set())
        lang = item.get("language")
        if isinstance(lang, str) and lang.strip(): groups[gid].add(lang.strip())
    return [{"fmtGrpId": k, "language_labels": sorted(v)} for k, v in sorted(groups.items())]

def extract_sessions(data):
    found = {}
    for item in walk(data):
        sid, show_time = item.get("sid"), item.get("showTime")
        if sid is None or show_time is None: continue
        sid = str(sid).strip()
        if sid:
            found[sid] = {k: item.get(k) for k in
                ("sid","showTime","lang","tags","scrnFmt","audi","subtitle","premiumLabel","fmtGrpId")}
    return list(found.values())

def make_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/json",
                      "Accept-Language": "en-IN,en;q=0.9"})
    proxy = os.environ.get("SEATFINDER_PROXY") or os.environ.get("HTTPS_PROXY")
    if proxy: s.proxies.update({"http": proxy, "https": proxy})
    return s

def fetch(session, url, timeout):
    r = session.get(url, timeout=timeout, allow_redirects=True)
    return r.status_code, r.url, r.text

def run(discovery_path, output_path, raw_dir, timeout=30):
    d = json.loads(Path(discovery_path).read_text(encoding="utf-8"))
    q = d.get("query") or {}
    movie = ((d.get("data") or {}).get("movie") or {}).get("district") or {}
    city, cid, slug = q.get("city") or "Chennai", str(movie.get("content_id") or ""), str(movie.get("slug") or "")
    report = {"report_type":"district_language_format_group_probe_v2",
      "method":"District movie-page __NEXT_DATA__ group extraction and one ?frmtid= request per group",
      "warning":"Evidence only. Never infer language from opaque IDs, auditorium labels or generic tags.",
      "query":{"movie":q.get("movie"),"city":city,"date":q.get("date"),"district_content_id":cid,"district_slug":slug},
      "page":{"status":"not_attempted","url":None,"final_url":None},
      "group_discovery":{"status":"not_attempted","groups_found":0,"groups":[]},
      "group_requests":[],"summary":{"groups_requested":0,"groups_succeeded":0,"session_records":0,
      "sessions_with_lang":0,"distinct_language_labels":[],"errors":[]}}
    raw = Path(raw_dir); raw.mkdir(parents=True,exist_ok=True)
    out = Path(output_path); out.parent.mkdir(parents=True,exist_ok=True)
    if not cid or not slug:
        report["page"]["status"]="missing_district_movie_identifier"
        report["summary"]["errors"].append("Discovery JSON has no District content_id and slug.")
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8"); return report
    city_slug = re.sub(r"[^a-z0-9]+","-",city.casefold()).strip("-")
    urls = [f"{BASE}/movies/{slug}-movie-tickets-in-{city_slug}-MV{cid}",
            f"{BASE}/movies/{slug}-movie-tickets-MV{cid}"]
    sess, data = make_session(), None
    for url in urls:
        try:
            status, final, html = fetch(sess,url,timeout)
            report["page"]={"status":status,"url":url,"final_url":final}
            (raw/"district_movie_page.html").write_text(html,encoding="utf-8")
            data = parse_next_data(html)
            if data is not None:
                (raw/"district_movie_page_next_data.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
                break
            report["summary"]["errors"].append(f"HTTP {status}: no valid __NEXT_DATA__ at {final}")
        except requests.RequestException as e:
            report["summary"]["errors"].append(f"Page request failed for {url}: {e}")
    if data is None:
        report["group_discovery"]["status"]="page_unavailable_or_schema_changed"
    else:
        groups=parse_groups(data)
        report["group_discovery"]={"status":"groups_found" if groups else "no_fmtGrpId_language_groups_observed",
                                   "groups_found":len(groups),"groups":groups}
        report["summary"]["groups_requested"]=len(groups)
        langs=set()
        for i,g in enumerate(groups,1):
            gid=g["fmtGrpId"]
            url=f"{report['page']['final_url']}?{urlencode({'frmtid':gid})}"
            item={"fmtGrpId":gid,"page_language_labels":g["language_labels"],"request_url":url,
                  "http_status":None,"status":"not_attempted","sessions_found":0,
                  "sessions_with_lang":0,"response_language_values":[],"error":None}
            try:
                status,final,html=fetch(sess,url,timeout)
                item["http_status"],item["final_url"]=status,final
                group_data=parse_next_data(html)
                if group_data is None:
                    item["status"]="no_valid_next_data"; item["error"]="No valid __NEXT_DATA__ JSON in group response."
                else:
                    sessions=extract_sessions(group_data)
                    values=sorted({str(x["lang"]).strip() for x in sessions if isinstance(x.get("lang"),str) and x["lang"].strip()})
                    item.update({"status":"success","sessions_found":len(sessions),
                      "sessions_with_lang":sum(1 for x in sessions if isinstance(x.get("lang"),str) and x["lang"].strip()),
                      "response_language_values":values,"sessions":sessions})
                    rawfile=raw/f"district_group_{i:03d}_{re.sub(r'[^A-Za-z0-9_-]','_',gid)}.json"
                    rawfile.write_text(json.dumps(group_data,ensure_ascii=False,indent=2),encoding="utf-8")
                    item["raw_json_file"]=str(rawfile)
                    report["summary"]["groups_succeeded"]+=1
                    report["summary"]["session_records"]+=len(sessions)
                    report["summary"]["sessions_with_lang"]+=item["sessions_with_lang"]
                    langs.update(values)
            except requests.RequestException as e:
                item["status"]="request_failed"; item["error"]=str(e)
                report["summary"]["errors"].append(f"Group {gid}: {e}")
            report["group_requests"].append(item)
        report["summary"]["distinct_language_labels"]=sorted(langs)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=False)); print(f"Wrote {out}")
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--discovery",required=True)
    p.add_argument("--output",default="output/district_language_group_probe_v2.json")
    p.add_argument("--raw-dir",default="output/district_group_raw")
    p.add_argument("--timeout",type=int,default=30)
    a=p.parse_args(); run(a.discovery,a.output,a.raw_dir,a.timeout)

if __name__=="__main__": main()
