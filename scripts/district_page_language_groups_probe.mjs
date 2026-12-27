#!/usr/bin/env node
/**
 * District public movie-page language/format group probe.
 *
 * This is an isolated diagnostic: it does not touch the production tracker.
 * It uses ordinary unauthenticated HTTPS GET requests only. It does not use
 * cookies, proxies, browser fingerprint changes, or access-control workarounds.
 *
 * Output: artifacts/district-page-language-probe.json
 */

import fs from "node:fs";
import path from "node:path";

const CITY = process.env.CITY || "chennai";
const TARGET_DATE = process.env.TARGET_DATE || new Date().toISOString().slice(0, 10);
const ORIGIN = "https://www.district.in";
const USER_AGENT = "Mozilla/5.0 (compatible; DugoutDistrictLanguageProbe/1.0)";
const MOVIES = [
  { name: "Avengers: Doomsday", slug: "avengers-doomsday", id: "176735" },
  { name: "Reality", slug: "reality", id: "235531" },
  { name: "King", slug: "king", id: "208857" },
  { name: "Dada", slug: "dada", id: "224943" },
];

function movieUrl(movie) {
  return `${ORIGIN}/movies/${movie.slug}-movie-tickets-in-${CITY}-MV${movie.id}`;
}

function extractNextData(html) {
  const match = html.match(/<script id="__NEXT_DATA__"[^>]*>([\\s\\S]*?)<\\/script>/);
  if (!match) return { data: null, error: "missing_next_data" };
  try {
    return { data: JSON.parse(match[1]), error: null };
  } catch (error) {
    return { data: null, error: `invalid_next_data: ${String(error)}` };
  }
}

async function getPage(url) {
  try {
    const response = await fetch(url, {
      headers: {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-IN,en;q=0.9",
      },
      redirect: "follow",
      signal: AbortSignal.timeout(30000),
    });
    const html = await response.text();
    return {
      url,
      status: response.status,
      ok: response.ok,
      contentType: response.headers.get("content-type"),
      html,
    };
  } catch (error) {
    return { url, status: null, ok: false, contentType: null, html: "", error: String(error) };
  }
}

function readServerState(nextData) {
  return nextData?.props?.pageProps?.data?.serverState ?? null;
}

function readGroups(serverState) {
  const groups = [];
  const contents = Object.values(serverState?.movieContents ?? {});
  for (const content of contents) {
    for (const group of content?.languageFormatGroups ?? []) {
      if (!group || !group.fmtGrpId) continue;
      groups.push({
        fmtGrpId: String(group.fmtGrpId),
        language: group.language == null ? null : String(group.language),
        raw: group,
      });
    }
  }
  const unique = new Map();
  for (const group of groups) unique.set(group.fmtGrpId, group);
  return [...unique.values()];
}

function readSessions(serverState) {
  const pages = Object.values(serverState?.movieSessions ?? {});
  const sessions = [];
  for (const page of pages) {
    for (const theatre of page?.arrangedSessions ?? []) {
      for (const session of theatre?.sessions ?? []) {
        sessions.push({
          cinema: theatre?.entityName ?? null,
          session_id: session?.sid == null ? null : String(session.sid),
          show_time_raw: session?.showTime ?? null,
          language_raw: session?.lang ?? null,
          screen_format_raw: session?.scrnFmt ?? null,
          screen_raw: session?.audi ?? null,
          premium_label_raw: session?.premiumLabel ?? null,
        });
      }
    }
  }
  return sessions;
}

async function probeMovie(movie) {
  const baseUrl = movieUrl(movie);
  const first = await getPage(baseUrl);
  const result = {
    movie: movie.name,
    movie_id: movie.id,
    base_url: baseUrl,
    status: "unknown",
    http_status: first.status,
    content_type: first.contentType,
    error: first.error ?? null,
    catalogue_languages: [],
    group_count: 0,
    language_format_groups: [],
    queried_groups: [],
    total_sessions: 0,
    sessions_by_language: {},
    sessions: [],
  };

  if (!first.ok) {
    result.status = first.status === 403 ? "blocked_403" : "http_error";
    return result;
  }

  const parsed = extractNextData(first.html);
  if (!parsed.data) {
    result.status = parsed.error === "missing_next_data" ? "missing_next_data" : "parse_error";
    result.error = parsed.error;
    return result;
  }

  const pageData = parsed.data?.props?.pageProps?.data ?? {};
  const serverState = pageData.serverState ?? {};
  result.catalogue_languages = (pageData.languages ?? pageData.movie?.languages ?? [])
    .map((item) => typeof item === "string" ? item : item?.name ?? item?.language ?? "")
    .filter(Boolean);

  const groups = readGroups(serverState);
  result.group_count = groups.length;
  result.language_format_groups = groups.map(({ raw, ...group }) => ({ ...group, raw }));

  if (groups.length === 0) {
    result.status = "no_language_format_groups";
    return result;
  }

  // Query every discovered language/format group, retaining the raw group ID.
  for (const group of groups) {
    const url = new URL(baseUrl);
    url.searchParams.set("frmtid", group.fmtGrpId);
    url.searchParams.set("fromdate", TARGET_DATE);
    const response = await getPage(url.toString());
    const queried = {
      fmtGrpId: group.fmtGrpId,
      language: group.language,
      http_status: response.status,
      error: response.error ?? null,
      status: response.ok ? "read" : response.status === 403 ? "blocked_403" : "http_error",
      selected_date: null,
      session_count: 0,
    };
    if (response.ok) {
      const groupParsed = extractNextData(response.html);
      if (groupParsed.data) {
        const state = readServerState(groupParsed.data) ?? {};
        const sessionPage = Object.values(state?.movieSessions ?? {})[0] ?? null;
        queried.selected_date = sessionPage?.meta?.selectedShowDate ?? null;
        const sessions = readSessions(state).map((session) => ({
          ...session,
          group_language: group.language,
          fmtGrpId: group.fmtGrpId,
        }));
        queried.session_count = sessions.length;
        result.sessions.push(...sessions);
      } else {
        queried.status = groupParsed.error;
      }
    }
    result.queried_groups.push(queried);
  }

  const deduped = new Map();
  for (const session of result.sessions) {
    const key = [session.session_id, session.cinema, session.show_time_raw, session.fmtGrpId].join("|");
    deduped.set(key, session);
  }
  result.sessions = [...deduped.values()];
  result.total_sessions = result.sessions.length;
  for (const session of result.sessions) {
    const language = session.language_raw || session.group_language || "unknown";
    result.sessions_by_language[language] = (result.sessions_by_language[language] ?? 0) + 1;
  }

  const blocked = result.queried_groups.some((group) => group.status === "blocked_403");
  const read = result.queried_groups.filter((group) => group.status === "read").length;
  result.status = blocked ? "partial_or_blocked" : read === groups.length ? "success" : "partial";
  return result;
}

async function main() {
  fs.mkdirSync("artifacts", { recursive: true });
  const report = {
    generated_at: new Date().toISOString(),
    city: CITY,
    target_date: TARGET_DATE,
    source: "District public movie pages",
    access_method: "plain unauthenticated HTTPS GET; no cookies or proxy",
    movies: [],
  };

  for (const movie of MOVIES) {
    const result = await probeMovie(movie);
    report.movies.push(result);
    console.log(JSON.stringify({
      movie: result.movie,
      status: result.status,
      http_status: result.http_status,
      catalogue_languages: result.catalogue_languages,
      group_count: result.group_count,
      sessions_by_language: result.sessions_by_language,
      queried_groups: result.queried_groups,
    }));
  }

  const output = path.join("artifacts", "district-page-language-probe.json");
  fs.writeFileSync(output, JSON.stringify(report, null, 2) + "\\n");
  console.log(`Wrote ${output}`);

  if (report.movies.every((movie) => movie.status === "blocked_403" || movie.status === "http_error")) {
    // A blocked source is a collection failure, not a successful zero-show result.
    process.exitCode = 2;
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
