#!/usr/bin/env python3
"""Parser for District's current mdp_page Next.js payload.

Kept separate from the legacy District HTML parser so the remote-browser
proof of concept cannot change SeatFinder or existing collection models.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


def parse_payload(root: dict[str, Any], requested_date: str) -> dict[str, Any]:
    props = root.get("props") or {}
    page_props = props.get("pageProps") or {}
    data = page_props.get("data") or {}
    if not isinstance(data, dict):
        raise ValueError("District pageProps.data is not an object")

    city = data.get("cityLabel") or data.get("cityName") or ""
    content_id = str(data.get("contentId") or "")
    server_state = data.get("serverState") or {}
    movie = (server_state.get("movieContents") or {}).get(content_id) or {}
    movie_title = movie.get("name")
    movie_language = movie.get("primary_language")

    session_sets = server_state.get("movieSessions") or {}
    matching_sets = []
    for key, value in session_sets.items():
        if not isinstance(value, dict):
            continue
        search_date = str(value.get("searchDate") or "")
        if search_date == requested_date or str(key).endswith(requested_date):
            matching_sets.append(value)

    if not matching_sets:
        raise ValueError(
            f"District payload has no movieSessions entry for {requested_date}"
        )

    venues_by_id: dict[str, dict[str, Any]] = {}
    shows_by_id: dict[str, dict[str, Any]] = {}

    for session_set in matching_sets:
        page_data = session_set.get("pageData") or {}
        for list_name in ("nearbyCinemas", "farCinemas"):
            cinema_list = page_data.get(list_name) or []
            if not isinstance(cinema_list, list):
                continue
            for cinema in cinema_list:
                if not isinstance(cinema, dict):
                    continue
                cinema_info = cinema.get("cinemaInfo") or {}
                venue_id = str(cinema.get("id") or cinema_info.get("providerId") or "")
                venue_name = cinema_info.get("name") or cinema_info.get("label") or ""
                if venue_id:
                    venues_by_id[venue_id] = {
                        "id": "D" + venue_id,
                        "name": venue_name,
                        "address": cinema_info.get("address"),
                        "city": cinema_info.get("city") or city,
                        "state": cinema_info.get("state"),
                        "latitude": cinema_info.get("latitude"),
                        "longitude": cinema_info.get("longitude"),
                        "timezone": cinema_info.get("timeZone"),
                    }

                for session in (cinema.get("sessions") or []) + (cinema.get("extraSessions") or []):
                    if not isinstance(session, dict):
                        continue
                    show_date = str(session.get("showDate") or "")
                    if show_date and show_date != requested_date:
                        continue
                    show_id = str(session.get("sid") or session.get("id") or "")
                    if not show_id:
                        continue

                    iso_time = session.get("showTimeISO") or session.get("showTimeLocal")
                    if not iso_time:
                        raw_time = session.get("showTime")
                        if raw_time:
                            # Fallback only: District's raw showTime is UTC wall time.
                            dt = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
                            if dt.tzinfo is None:
                                from datetime import timezone, timedelta
                                dt = dt.replace(tzinfo=timezone.utc)
                            iso_time = dt.astimezone(timezone(timedelta(minutes=330))).isoformat()
                    categories = []
                    for area in session.get("areas") or []:
                        if not isinstance(area, dict):
                            continue
                        capacity = area.get("sTotal", area.get("seatsTotal"))
                        available = area.get("sAvail", area.get("seatsAvail"))
                        taken = None
                        if isinstance(capacity, (int, float)) and isinstance(available, (int, float)):
                            taken = max(0, capacity - available)
                        categories.append({
                            "category": area.get("label") or area.get("code"),
                            "category_code": area.get("code"),
                            "price": area.get("price"),
                            "capacity": capacity,
                            "available": available,
                            "taken_including_possible_holds": taken,
                        })

                    venue_key = str(cinema.get("id") or session.get("cid") or "")
                    shows_by_id[show_id] = {
                        "show_id": show_id,
                        "venue_id": "D" + venue_key if venue_key else None,
                        "venue_name": venue_name,
                        "screen": session.get("audi") or "",
                        "starts_at_ist": iso_time,
                        "show_date": show_date or requested_date,
                        "show_time_text": session.get("showTimeText"),
                        "language_raw": session.get("lang"),
                        "movie_primary_language": movie_language,
                        "format_raw": session.get("scrnFmt") or "",
                        "premium_flag_raw": session.get("premium"),
                        "premium_label_raw": session.get("premiumLabel"),
                        "screen_audio_experience_raw": session.get("audi"),
                        "tags_raw": session.get("tags") or [],
                        "seat_categories": categories,
                        "total_capacity_reported": session.get("total"),
                        "available_seats_reported": session.get("avail"),
                        "seat_data_complete": bool(categories) and all(
                            item["capacity"] is not None
                            and item["available"] is not None
                            and item["price"] is not None
                            for item in categories
                        ),
                        "sold_count_verified": None,
                        "taken_count_unverified": (
                            max(0, session.get("total") - session.get("avail"))
                            if isinstance(session.get("total"), (int, float))
                            and isinstance(session.get("avail"), (int, float))
                            else None
                        ),
                        "sales_status": "unverified_taken_may_include_holds",
                    }

    shows = sorted(
        shows_by_id.values(),
        key=lambda item: (item.get("starts_at_ist") or "", item.get("venue_name") or ""),
    )
    venues = sorted(venues_by_id.values(), key=lambda item: item.get("name") or "")
    return {
        "schema_version": 1,
        "parser": "district-mdp-page-v1",
        "movie_title": movie_title,
        "movie_content_id": content_id,
        "movie_primary_language": movie_language,
        "city": city,
        "date": requested_date,
        "venues": venues,
        "shows": shows,
    }
