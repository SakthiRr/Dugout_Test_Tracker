#!/usr/bin/env node
/**
 * District Alerts language-group extraction, adapted for the Dugout diagnostic.
 *
 * SeatFinder remains the showtime-entry/collection stage. This second stage
 * ports District Alerts' documented __NEXT_DATA__ -> movieContents ->
 * languageFormatGroups -> fmtGrpId -> movieSessions method.
 *
 * It uses ordinary public-page HTTPS GET only. No cookies, proxies, browser
 * challenge fallback, or access-control workarounds.
 */
import fs from "node:fs";
import path from "node:path";

const CITY = process.env.CITY || "chennai";
const DATE = process.env.TARGET_DATE || "2026-12-27";
const OUT = "lab-output/district-alerts-language";
const MOVIES = [
  { name: "Avengers: Doomsday", slug: "avengers-doomsday", code: "MV176735" },
  { name: "Reality", slug: "reality", code: "MV235531" },
  { name: "King", slug: "king", code: "MV208857" },
  { name: "Dada", slug: "dada", code: "MV224943" },
];
const UA = "Mozilla/5.0 (compatible; DugoutDistrictLanguageAudit/1.0)";

function pageUrl(movie, fmtGrpId = "", date = "") {
  const base = `https://www.district.in/movies/${movie.slug}-movie-tickets-in-${CITY}-${movie.code}`;
  const params = new URLSearchParams();
  if (fmtGrpId) params.set("frmtid", fmtGrpId);
  if (date) params.set("fromdate", date);
  return params.size ? `${base}?${params.toString()}` : base;
}
function parseNextData(html) {
  const m = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/);
  if (!m) return null;
  try { return JSON.parse(m[1]); } catch { return null; }
}
function firstValue(obj) {
  if (!obj || typeof obj !== "object") return null;
  return Object.values(obj)[0] ?? null;
}
async function getPage(url) {
  try {
    const response = await fetch(url, {
      headers: { "User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9" },
      redirect: "follow",
    });
    if (!response.ok) {
      return { ok: false, http_status: response.status, url };
    }
    const html = await response.text();
    const nextData = parseNextData(html);
    if (!nextData) return { ok: false, http_status: response.status, error: "NEXT_DATA_NOT_FOUND", url };
    return { ok: true, http_status: response.status, url, data: nextData?.props?.pageProps?.data ?? null };
  } catch (error) {
    return { ok: false, error: String(error), url };
  }
}
function sessionRecords(sessionPage, language, fmtGrpId) {
  const out = [];
  for (const theatre of sessionPage?.arrangedSessions ?? []) {
    for (const s of theatre?.sessions ?? []) {
      if (!s?.sid || !s?.showTime) continue;
      out.push({
        language,
        fmtGrpId,
        district_session_id: String(s.sid),
        cinema_name: String(theatre.entityName ?? ""),
        show_time_raw: String(s.showTime),
        audi: s.audi ?? null,
        screen_format: s.scrnFmt ?? null,
        premium_label: s.premiumLabel ?? null,
      });
    }
  }
  return out;
}
async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const seatfinderPath = "lab-output/discovery";
  const results = [];
  for (const movie of MOVIES) {
    const base = await getPage(pageUrl(movie));
    const serverState = base.data?.serverState;
    const contents = firstValue(serverState?.movieContents);
    const groups = (contents?.languageFormatGroups ?? [])
      .filter(g => g?.fmtGrpId)
      .map(g => ({ language: String(g.language ?? ""), fmtGrpId: String(g.fmtGrpId) }));
    const item = {
      movie: movie.name, city: CITY, requested_date: DATE,
      base_page: { ok: base.ok, http_status: base.http_status, error: base.error ?? null, url: base.url },
      language_groups: groups, sessions: [], group_requests: [],
    };
    if (base.ok && groups.length === 0) item.warning = "Page readable but no languageFormatGroups were found; this is not proof of a single-language release.";
    for (const group of groups) {
      const page = await getPage(pageUrl(movie, group.fmtGrpId, DATE));
      const sessionPage = firstValue(page.data?.serverState?.movieSessions);
      const showDates = sessionPage?.meta?.showDates ?? [];
      const selected = sessionPage?.meta?.selectedShowDate ?? null;
      const dateMatches = showDates.includes(DATE) && (!selected || selected === DATE);
      const rows = page.ok && dateMatches ? sessionRecords(sessionPage, group.language, group.fmtGrpId) : [];
      item.group_requests.push({
        language: group.language, fmtGrpId: group.fmtGrpId,
        http_status: page.http_status ?? null, ok: page.ok,
        error: page.error ?? null, returned_show_dates: showDates,
        selected_show_date: selected, requested_date_confirmed: dateMatches,
        session_count: rows.length, url: page.url,
      });
      item.sessions.push(...rows);
    }
    // Cross-link only exact IDs. Do not infer language from time/cinema proximity.
    const seatFile = path.join(seatfinderPath, movie.name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") + ".json");
    let seatShows = [];
    try {
      const payload = JSON.parse(fs.readFileSync(seatFile, "utf8"));
      seatShows = payload?.data?.shows ?? [];
    } catch {}
    const seatIds = new Set(seatShows.map(s => String(s.show_id ?? s.id ?? "")).filter(Boolean));
    item.seatfinder_show_count = seatShows.length;
    item.exact_session_id_matches_to_seatfinder = item.sessions.filter(s => seatIds.has(s.district_session_id)).length;
    item.status = !base.ok ? (base.http_status === 403 ? "blocked_403" : "page_request_failed")
      : groups.length === 0 ? "no_language_groups_found"
      : item.group_requests.some(g => g.http_status === 403) ? "some_group_requests_blocked"
      : "parsed";
    results.push(item);
    console.log(JSON.stringify({
      movie: item.movie, status: item.status, language_groups: groups.length,
      extracted_sessions: item.sessions.length, seatfinder_show_count: item.seatfinder_show_count,
      exact_session_id_matches_to_seatfinder: item.exact_session_id_matches_to_seatfinder,
    }));
  }
  const summary = {
    collector: "SeatFinder for District showtime discovery; District Alerts languageFormatGroups extraction",
    method: "District Alerts __NEXT_DATA__/movieContents/languageFormatGroups/fmtGrpId parser",
    access_method: "ordinary public HTTPS GET only; no browser fallback, cookies, proxies, or access-control workaround",
    city: CITY, target_date: DATE,
    movies: results,
    total_language_groups: results.reduce((n, x) => n + x.language_groups.length, 0),
    total_district_alerts_sessions: results.reduce((n, x) => n + x.sessions.length, 0),
  };
  fs.writeFileSync(path.join(OUT, "district_alerts_language_report.json"), JSON.stringify(summary, null, 2) + "\n");
}
main().catch(err => {
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, "district_alerts_language_report.json"), JSON.stringify({ status: "error", error: String(err) }, null, 2) + "\n");
  console.error(err);
  process.exitCode = 1;
});
