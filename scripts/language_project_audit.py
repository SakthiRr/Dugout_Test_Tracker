#!/usr/bin/env python3
"""Read-only language discovery experiment for District and BookMyShow."""
import json, os, re, time, traceback
from datetime import datetime, timezone
from pathlib import Path

OUT = Path("language-project-audit")
OUT.mkdir(exist_ok=True)
DATE = os.getenv("TARGET_DATE", "2026-12-27")
CITY = os.getenv("CITY", "chennai")
MOVIES = [
    {"name": "Avengers: Doomsday", "district_id": "176735",
     "district_slug": "avengers-doomsday-movie-tickets-in-chennai",
     "district_known_ids": {"English": "Mm5dpqTqJz", "Hindi": "zdwDdFFDqQ", "Tamil": "chjP5dFQh1"}},
    {"name": "Reality", "district_id": "235531",
     "district_slug": "reality-movie-tickets-in-chennai",
     "district_known_ids": {"Telugu": "uh82lyqhyq8"}},
]
LAT, LNG = "12.959950527158433", "80.12616146673949"
results = {"generated_at": datetime.now(timezone.utc).isoformat(), "date": DATE, "city": CITY,
           "scope": "read-only low-volume experiment; no booking actions", "movies": []}

def district_probe(movie):
    import requests
    from urllib.parse import urlencode
    result = {"page_status": None, "page_frmtids": [], "language_queries": [], "error": None}
    base = "https://www.district.in/movies/" + movie["district_slug"] + "-MV" + movie["district_id"] + "?fromdate=" + DATE
    headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36",
               "Accept": "text/html,application/xhtml+xml,application/json",
               "api_source": "district", "x-app-type": "ed_mweb"}
    s = requests.Session()
    try:
        page = s.get(base, headers=headers, timeout=18)
        result["page_status"] = page.status_code
        if page.ok:
            result["page_frmtids"] = sorted(set(re.findall(r'frmtid[=\\%3D]+([A-Za-z0-9]{6,20})', page.text, re.I)))
        else:
            result["page_error_excerpt"] = page.text[:180]
    except Exception as e:
        result["page_error"] = str(e)
    candidates = dict(movie["district_known_ids"])
    for idx, code in enumerate(result["page_frmtids"]):
        candidates.setdefault("page_discovered_" + str(idx+1), code)
    for language, code in candidates.items():
        q = {"version":"3","site_id":"1","channel":"mweb","child_site_id":"1","platform":"district",
             "movieCode":code,"city_key":"chennai","content_id":movie["district_id"],"date":DATE,
             "latitude":LAT,"longitude":LNG,"cinemaOrderLogic":"3"}
        url = "https://www.district.in/gw/consumer/movies/v5/movie?" + urlencode(q)
        h = dict(headers)
        h.update({"x-guest-token": str(int(time.time()*1000))+"_000000000000000000_"+ "audit1234567",
                  "x-request-id": "dugout-language-audit"})
        try:
            r = s.get(url, headers=h, timeout=18)
            item = {"language_label":language,"frmtid":code,"http_status":r.status_code}
            if r.status_code == 200:
                data = r.json()
                cinemas = (data.get("pageData") or {}).get("nearbyCinemas", []) + (data.get("pageData") or {}).get("farCinemas", [])
                sessions = []
                for c in cinemas:
                    ci = c.get("cinemaInfo") or {}
                    for sh in c.get("sessions") or []:
                        sessions.append({"session_id":str(sh.get("sid") or ""),"cinema_id":str(c.get("id") or ""),
                                         "cinema":ci.get("name"),"time":sh.get("showTime"),
                                         "screen":sh.get("audi"),"format":sh.get("scrnFmt")})
                item["cinema_count"] = len(cinemas)
                item["session_count"] = len(sessions)
                item["sessions"] = sessions
                item["show_dates"] = (data.get("meta") or {}).get("showDates", [])
            elif r.status_code not in (204,):
                item["body_excerpt"] = r.text[:180]
            result["language_queries"].append(item)
        except Exception as e:
            result["language_queries"].append({"language_label":language,"frmtid":code,"error":str(e)})
        time.sleep(1.2)
    return result

def bms_probe(movie):
    result = {"movie_candidates": [], "languages": [], "error": None}
    try:
        from bms_scraper import BookMyShowScraper
        from bms_scraper.parser import BMSParser
        scraper = BookMyShowScraper(timeout=18)
        all_movies = scraper.get_movies(city=CITY)
        matches = [m for m in all_movies if " ".join(movie["name"].lower().replace(":", " ").split()) in
                   " ".join(m.title.lower().replace(":", " ").split()) or
                   m.title.lower() in movie["name"].lower()]
        result["movie_candidates"] = [{"title":m.title,"event_code":m.code,"languages":m.languages} for m in matches[:5]]
        if not matches:
            return result
        base = matches[0]
        url, code, target_date = scraper._build_showtimes_url(base.code, CITY, DATE.replace("-",""))
        html = scraper._fetch_html_sync(url)
        state = BMSParser.extract_initial_state(html)
        lang_map = BMSParser.extract_language_event_codes(state)
        result["language_event_codes"] = lang_map
        for lang in sorted(lang_map):
            try:
                venues = scraper.get_showtimes(base.code, city=CITY, date=DATE.replace("-",""), language=lang)
                sessions = []
                for venue in venues:
                    for sh in venue.showtimes:
                        sessions.append({"cinema":venue.venue_name,"cinema_id":venue.venue_code,
                                         "time":sh.show_time,"format":sh.format,
                                         "session_id":None})
                result["languages"].append({"language":lang,"event_codes":lang_map[lang],
                                            "cinema_count":len(venues),"session_count":len(sessions),
                                            "sessions":sessions,
                                            "session_id_note":"The project's normalized model omits BMS session IDs; match by cinema/date/time/format unless raw response is separately parsed."})
                time.sleep(1.2)
            except Exception as e:
                result["languages"].append({"language":lang,"event_codes":lang_map[lang],"error":str(e)})
    except Exception as e:
        result["error"] = str(e)
        result["traceback"] = traceback.format_exc(limit=3)
    return result

for movie in MOVIES:
    print("AUDITING", movie["name"])
    item = {"movie":movie["name"],"district":district_probe(movie),"bookmyshow":bms_probe(movie)}
    results["movies"].append(item)
    (OUT / (re.sub(r"[^a-z0-9]+","-",movie["name"].lower()).strip("-")+".json")).write_text(json.dumps(item,ensure_ascii=False,indent=2))
    print(json.dumps({"movie":movie["name"],"district_page_status":item["district"].get("page_status"),
                      "district_language_queries":[(x.get("language_label"),x.get("http_status"),x.get("session_count")) for x in item["district"].get("language_queries",[])],
                      "bms_candidates":item["bookmyshow"].get("movie_candidates"),
                      "bms_languages":[(x.get("language"),x.get("session_count")) for x in item["bookmyshow"].get("languages",[])]},ensure_ascii=False))
(OUT / "summary.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
