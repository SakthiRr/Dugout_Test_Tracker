import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { extractLanguageSessions, mergePages, parseNextData } from "../../scripts/seatsniper_district_language_adapter.mjs";

const fixture = fs.readFileSync(new URL("./movie.html", import.meta.url), "utf8");

test("extracts language and attaches it to every session from its group", () => {
  const result = extractLanguageSessions(fixture, "seatsniper-reference-fixture");
  assert.equal(result.language_groups.length, 1);
  assert.equal(result.language_groups[0].language, "Hindi");
  assert.equal(result.sessions.length, 4);
  assert.ok(result.sessions.every(s => s.language === "Hindi"));
  assert.ok(result.sessions.every(s => s.fmtGrpId === "rTb7Dmwvuo"));
  assert.ok(result.sessions.every(s => s.session_id && s.session_identity));
});

test("discovers multiple groups and preserves each group's session language", () => {
  const root = parseNextData(fixture);
  const data = root.props.pageProps.data;
  const movie = data.serverState.movieContents[data.contentId];
  const original = data.serverState.movieSessions["rtb7dmwvuo"];
  movie.languageFormatGroups.push({
    language: "Tamil", lang: "Tamil", native_language: "தமிழ்",
    format: "TamilGroup", fmtGrpId: "TamilGroup"
  });
  const tamil = structuredClone(original);
  const firstCinema = tamil.pageData.nearbyCinemas[0];
  firstCinema.sessions = firstCinema.sessions.slice(0, 1).map(s => ({ ...s, sid: "TAMIL-SESSION-1" }));
  firstCinema.extraSessions = [];
  tamil.pageData.nearbyCinemas = [firstCinema];
  tamil.pageData.farCinemas = [];
  data.serverState.movieSessions.tamilgroup = tamil;
  const multiHtml = fixture.replace(
    /(<script\\b[^>]*\\bid=["']__NEXT_DATA__["'][^>]*>)([\\s\\S]*?)(<\\/script>)/i,
    (_, open, _json, close) => open + JSON.stringify(root) + close
  );
  const parsed = extractLanguageSessions(multiHtml, "synthetic-multi-group");
  assert.equal(parsed.language_groups.length, 2);
  assert.ok(parsed.sessions.some(s => s.language === "Hindi"));
  assert.ok(parsed.sessions.some(s => s.language === "Tamil" && s.session_id === "TAMIL-SESSION-1"));
});

test("deduplicates same session identity but flags conflicting language attribution", () => {
  const base = extractLanguageSessions(fixture);
  const duplicate = structuredClone(base);
  duplicate.sessions[0].language = "Tamil";
  const merged = mergePages([base, duplicate]);
  const conflict = merged.sessions.find(s => s.session_identity === base.sessions[0].session_identity);
  assert.equal(conflict.language, "");
  assert.equal(conflict.evidence, "conflicting_language_group");
  assert.deepEqual(conflict.language_candidates.sort(), ["Hindi", "Tamil"]);
});

test("missing page data fails closed instead of returning no shows", () => {
  assert.throws(() => extractLanguageSessions("<html>403 Forbidden</html>"), /missing __NEXT_DATA__/);
});
