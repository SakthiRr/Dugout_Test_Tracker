#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
function fail(message) { throw new Error(message); }
function record(value) { return value && typeof value === "object" && !Array.isArray(value); }
export function parseNextData(html) {
  const match = html.match(/<script\b[^>]*\bid=["']__NEXT_DATA__["'][^>]*>([\s\S]*?)<\/script>/i);
  if (!match) fail("missing __NEXT_DATA__ script");
  try { return JSON.parse(match[1]); } catch { fail("invalid __NEXT_DATA__ JSON"); }
}
function addClaim(byIdentity, session) {
  const old = byIdentity.get(session.session_identity);
  if (!old) { byIdentity.set(session.session_identity, session); return; }
  const candidates = [...new Set([...(old.language_candidates || [old.language]), ...(session.language_candidates || [session.language])].filter(Boolean))];
  if (candidates.length > 1 || old.evidence === "conflicting_language_group" || session.evidence === "conflicting_language_group") {
    byIdentity.set(session.session_identity, { ...old, language: "", evidence: "conflicting_language_group", language_candidates: candidates });
  }
}
export function extractLanguageSessions(html, source = "district-page") {
  const root = parseNextData(html), data = root?.props?.pageProps?.data, state = data?.serverState;
  if (!record(data) || !record(state) || !record(state.movieContents) || !record(state.movieSessions)) fail("missing District movieContents or movieSessions");
  const contentId = String(data.contentId ?? ""), movie = state.movieContents[contentId];
  if (!record(movie) || !Array.isArray(movie.languageFormatGroups)) fail("missing languageFormatGroups");
  const groups = movie.languageFormatGroups, byIdentity = new Map();
  for (const group of groups) {
    if (!record(group)) continue;
    const language = String(group.language ?? group.lang ?? "").trim();
    const fmtGrpId = String(group.fmtGrpId ?? group.format ?? "").trim();
    if (!language || !fmtGrpId) continue;
    const sessionPayload = state.movieSessions[fmtGrpId.toLowerCase()];
    if (!record(sessionPayload)) continue;
    const pageData = sessionPayload.pageData ?? sessionPayload;
    if (!record(pageData)) continue;
    const cinemas = [...(Array.isArray(pageData.nearbyCinemas) ? pageData.nearbyCinemas : []), ...(Array.isArray(pageData.farCinemas) ? pageData.farCinemas : [])];
    for (const cinema of cinemas) {
      if (!record(cinema)) continue;
      const info = cinema.cinemaInfo ?? {}, cinemaId = String(cinema.id ?? info.id ?? ""), venueName = String(info.name ?? info.label ?? "");
      const entries = [...(Array.isArray(cinema.sessions) ? cinema.sessions : []), ...(Array.isArray(cinema.extraSessions) ? cinema.extraSessions : [])];
      for (const s of entries) {
        if (!record(s) || s.sid == null) continue;
        const sid = String(s.sid), providerId = String(s.pid ?? info.providerId ?? ""), movieId = String(s.mid ?? "");
        const identity = [cinemaId, providerId, sid, movieId].join(":");
        addClaim(byIdentity, {
          platform: "district", movie_content_id: contentId, language,
          language_native: String(group.native_language ?? ""), fmtGrpId,
          session_id: sid, session_identity: identity,
          cinema_id: String(s.cid ?? cinemaId), provider_id: providerId,
          district_movie_code: movieId, cinema_name: venueName,
          show_time: String(s.showTime ?? ""), projection_format: String(s.scrnFmt ?? ""),
          audio: String(s.audi ?? ""), premium: s.premium ?? null, source,
          evidence: "confirmed_group_session"
        });
      }
    }
  }
  return {
    movie_content_id: contentId, movie_title: String(movie.name ?? ""),
    language_groups: groups.map(g => ({ language: String(g?.language ?? g?.lang ?? ""), fmtGrpId: String(g?.fmtGrpId ?? g?.format ?? "") })).filter(g => g.language && g.fmtGrpId),
    sessions: [...byIdentity.values()]
  };
}
export function mergePages(pages) {
  const merged = new Map(), groups = new Map();
  for (const page of pages) {
    for (const group of page.language_groups) groups.set(group.fmtGrpId.toLowerCase(), group);
    for (const session of page.sessions) addClaim(merged, session);
  }
  return { language_groups: [...groups.values()], sessions: [...merged.values()] };
}
const inputDir = process.env.DISTRICT_FIXTURE_DIR || "tests/fixtures/district-language";
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const files = fs.existsSync(inputDir) ? fs.readdirSync(inputDir).filter(f => f.endsWith(".html")).sort() : [];
  const pages = files.map(file => extractLanguageSessions(fs.readFileSync(path.join(inputDir, file), "utf8"), file));
  const result = mergePages(pages);
  const report = { mode:"fixture_only_no_network", pages_read:files.length, language_group_count:result.language_groups.length, language_groups:result.language_groups, session_count:result.sessions.length, sessions:result.sessions, note:"Fixture parser validation only; not evidence of live District availability." };
  fs.mkdirSync("lab-output/seatsniper-language-adapter", { recursive:true });
  fs.writeFileSync("lab-output/seatsniper-language-adapter/report.json", JSON.stringify(report,null,2)+"\n");
  console.log(JSON.stringify({ ...report, sessions:result.sessions.length ? "[written to artifact]" : [] },null,2));
}
