#!/usr/bin/env python3
"""Independent District page collector. Does not import or invoke SeatFinder."""
from __future__ import annotations
import argparse, difflib, json, re, sys, time
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin
import requests

BASE = "https://www.district.in"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
HEADERS = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"}
S = requests.Session()
S.headers.update(HEADERS)

def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").casefold()).strip()

def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").casefold()).strip("-")

def retry_after(value):
    if not value: return None
    try: return datetime.now(timezone.utc) + timedelta(seconds=max(0, int(float(value))))
    except (ValueError, TypeError):
        try:
            dt = parsedate_to_datetime(value)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception: return None

def get_movie():
    r = S.get(BASE + "/movies/", timeout=30)
    r.raise_for_status()
    found = {}
    for raw, movie_id in re.findall(r"/movies/([a-z0-9-]+?)-MV(\d{4,7})", r.text, re.I):
        clean = re.sub(r"-in-[a-z0-9-]+$", "", raw, flags=re.I)
        clean = re.sub(r"-movie-tickets$", "", clean, flags=re.I)
        found[movie_id] = {"id": movie_id, "slug": clean, "name": clean.replace("-", " ")}
    return list(found.values()), r.url

def match_movie(title, catalog):
    wanted = norm(title)
    ranked = sorted(catalog, key=lambda x: difflib.SequenceMatcher(None, wanted, norm(x["name"])).ratio(), reverse=True)
    if not ranked: raise RuntimeError("District movie catalogue returned no movie entries")
    score = difflib.SequenceMatcher(None, wanted, norm(ranked[0]["name"])).ratio()
    if score < 0.62:
        raise RuntimeError(f"No confident District movie match for {title!r}; closest was {ranked[0]['name']!r} ({score:.2f})")
    return ranked[0], score

def extract_page(html, date):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m: raise RuntimeError("District page has no __NEXT_DATA__ payload")
    root = json.loads(m.group(1))
    data = ((root.get("props") or {}).get("pageProps") or {}).get("data") or {}
    venues = []
    def walk(o, depth=0):
        if depth > 14 or not isinstance(o, (dict, list)): return
        if isinstance(o, dict):
            if isinstance(o.get("sessions"), list) and isinstance(o.get("cinemaInfo"), dict):
                venues.append(o); return
            for v in o.values(): walk(v, depth+1)
        else:
            for v in o: walk(v, depth+1)
    walk(data)
    shows=[]
    for v in venues:
        ci=v.get("cinemaInfo") or {}
        for s in (v.get("sessions") or []) + (v.get("extraSessions") or []):
            raw_time=s.get("showTime")
            starts=None
            if raw_time:
                try:
                    # District payload timestamps are UTC without a zone marker; convert to IST.
                    dt=datetime.fromisoformat(str(raw_time).replace("Z","+00:00"))
                    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
                    starts=(dt+timedelta(minutes=330)).isoformat()
                except ValueError: pass
            if starts and starts[:10] != date:
                continue
            categories=[]
            for a in s.get("areas") or []:
                total=a.get("sTotal", a.get("seatsTotal"))
                avail=a.get("sAvail", a.get("seatsAvail"))
                categories.append({
                    "category": a.get("label") or a.get("code"),
                    "price": a.get("price"),
                    "capacity": total,
                    "available": avail,
                    "taken_including_possible_holds": max(0, total-avail) if isinstance(total,(int,float)) and isinstance(avail,(int,float)) else None
                })
            shows.append({
                "show_id": str(s.get("sid") or s.get("id") or ""),
                "venue_id": "D"+str(v.get("id") or ""),
                "venue_name": ci.get("name") or ci.get("label") or "",
                "screen": s.get("audi") or "",
                "starts_at_ist": starts,
                "show_date_requested": date,
                "format_raw": s.get("scrnFmt") or "",
                "language_raw": s.get("language"),
                "seat_categories": categories,
                "seat_data_complete": bool(categories) and all(x["capacity"] is not None and x["available"] is not None and x["price"] is not None for x in categories),
                "sales_status": "unverified_taken_may_include_holds"
            })
    return {"movie_title": data.get("movieName"), "city": data.get("cityLabel") or data.get("cityName"), "venues": [{"id":"D"+str(v.get("id") or ""), "name":(v.get("cinemaInfo") or {}).get("name")} for v in venues], "shows": shows}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--movie", required=True)
    p.add_argument("--dates", required=True, help="Comma-separated YYYY-MM-DD dates")
    p.add_argument("--cities", required=True, help="Comma-separated District city slugs, e.g. chennai,coimbatore")
    p.add_argument("--output", default="output/district_page_collector")
    p.add_argument("--delay", type=float, default=2.0)
    a=p.parse_args()
    dates=[x.strip() for x in a.dates.split(",") if x.strip()]
    cities=[x.strip().casefold() for x in a.cities.split(",") if x.strip()]
    if not dates or not cities: raise ValueError("At least one date and city are required")
    for d in dates:
        datetime.strptime(d,"%Y-%m-%d")
    out=Path(a.output); (out/"raw").mkdir(parents=True,exist_ok=True)
    report={"schema_version":1,"workflow":"district-page-collector-independent","generated_at":datetime.now(timezone.utc).isoformat(),"movie_input":a.movie,"dates":dates,"cities":cities,"source":"District public movie pages","seatfinder_used":False,"totals":{"requests":0,"success":0,"empty":0,"failed":0,"rate_limited":0,"shows":0},"results":[],"shows":[]}
    catalog, catalog_url=get_movie()
    movie, score=match_movie(a.movie,catalog)
    report["movie_match"]={"title":movie["name"],"district_movie_id":movie["id"],"slug":movie["slug"],"match_score":round(score,3),"catalog_url":catalog_url}
    seen=set()
    for city in cities:
        url=f"{BASE}/movies/{movie['slug']}-movie-tickets-in-{city}-MV{movie['id']}"
        for date in dates:
            item={"city":city,"date":date,"url":url,"status":"failed"}
            report["totals"]["requests"]+=1
            try:
                if a.delay: time.sleep(a.delay)
                r=S.get(url,params={"fromdate":date},timeout=35)
                item["http_status"]=r.status_code
                if r.status_code==429:
                    until=retry_after(r.headers.get("Retry-After"))
                    item.update({"status":"rate_limited","retry_after":r.headers.get("Retry-After"),"cooldown_until":until.isoformat() if until else None})
                    report["totals"]["rate_limited"]+=1
                elif r.status_code==404:
                    item.update({"status":"city_or_movie_page_not_found"})
                    report["totals"]["failed"]+=1
                else:
                    r.raise_for_status()
                    parsed=extract_page(r.text,date)
                    raw_path=out/"raw"/city/(date+".json"); raw_path.parent.mkdir(parents=True,exist_ok=True)
                    raw_path.write_text(json.dumps({"url":r.url,"http_status":r.status_code,"payload":parsed},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
                    shows=parsed["shows"]
                    for sh in shows:
                        key=sh["show_id"]
                        if not key or key in seen: continue
                        seen.add(key)
                        report["shows"].append({"state":None,"city":city,"platform":"district","movie":movie["name"],**sh,"source_url":r.url})
                    item.update({"status":"success" if shows else "success_empty","show_count":len(shows),"venue_count":len(parsed["venues"]),"raw_file":str(raw_path)})
                    report["totals"]["success"]+=1
                    if not shows: report["totals"]["empty"]+=1
                    report["totals"]["shows"]+=len(shows)
            except Exception as e:
                item["error"]=str(e)[:1500]
                report["totals"]["failed"]+=1
            report["results"].append(item)
            print(json.dumps(item,ensure_ascii=False),flush=True)
    report["shows"].sort(key=lambda x:(x["city"],x.get("starts_at_ist") or "",x.get("venue_name") or ""))
    (out/"district_showtimes.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    summary={k:v for k,v in report.items() if k!="shows"}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["totals"],ensure_ascii=False))
    # Keep partial success artifacts even if some cities are rate-limited.
    if report["totals"]["success"]==0: return 2
    return 0

if __name__=="__main__":
    try: raise SystemExit(main() or 0)
    except Exception as e:
        print("FATAL:",e,file=sys.stderr); raise SystemExit(1)
