#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
const isRecord = v => v && typeof v === "object" && !Array.isArray(v);
const key = (cinemaId, sessionId) => String(cinemaId) + "::" + String(sessionId);
export function joinLanguageRecords(languageReport, seatFinderPayloads) {
  const index = new Map();
  for (const session of languageReport.sessions || []) {
    if (!session.session_id || !session.cinema_id) continue;
    const k = key(session.cinema_id, session.session_id);
    if (!index.has(k)) index.set(k, []);
    index.get(k).push(session);
  }
  const output = [];
  for (const payload of seatFinderPayloads) {
    const shows = Array.isArray(payload) ? payload : (payload?.data?.shows || payload?.shows || []);
    for (const show of shows) {
      if (!isRecord(show) || String(show.platform || "district").toLowerCase() !== "district") continue;
      const refs = show.refs || {}, sessionId = refs.session_id ?? show.session_id;
      const cinemaId = refs.cinema_id ?? show.cinema_id ?? show.venue?.id, base = { ...show };
      if (sessionId == null || cinemaId == null) {
        output.push({ ...base, language_evidence:{ status:"unknown", reason:"missing_exact_session_or_cinema_id", source:"seatsniper_session_group_join" }});
        continue;
      }
      let candidates = index.get(key(cinemaId, sessionId)) || [];
      const seatProvider = refs.provider_id ?? show.provider_id;
      if (seatProvider != null && seatProvider !== "") candidates = candidates.filter(c => !c.provider_id || String(c.provider_id) === String(seatProvider));
      const languages = [...new Set(candidates.flatMap(c => c.evidence === "conflicting_language_group" ? (c.language_candidates || []) : [c.language]).filter(Boolean))];
      const hasConflict = candidates.some(c => c.evidence === "conflicting_language_group") || languages.length > 1;
      const existing = String(show.language || "").trim();
      const matchedBy = ["cinema_id","session_id",...(seatProvider ? ["provider_id"] : [])];
      if (hasConflict || (existing && languages.length === 1 && existing.toLowerCase() !== languages[0].toLowerCase())) {
        output.push({ ...base, language:"", language_evidence:{ status:"conflict", reason:hasConflict ? "multiple_language_group_claims" : "seatfinder_language_disagrees", candidates:[...new Set([...languages,...(existing ? [existing] : [])])], matched_by:matchedBy, source:"seatsniper_session_group_join" }});
      } else if (candidates.length && languages.length === 1) {
        output.push({ ...base, language:languages[0], language_evidence:{ status:"confirmed", reason:"exact_district_session_group_match", candidates:languages, matched_by:matchedBy, fmtGrpIds:[...new Set(candidates.map(c=>c.fmtGrpId).filter(Boolean))], source:"seatsniper_session_group_join" }});
      } else {
        output.push({ ...base, language_evidence:{ status:"unknown", reason:candidates.length ? "no_unambiguous_language_claim" : "no_exact_session_match", candidates:languages, matched_by:matchedBy, source:"seatsniper_session_group_join" }});
      }
    }
  }
  return { schema_version:1, mode:"offline_exact_id_join", input_language_sessions:(languageReport.sessions||[]).length, output_show_count:output.length, counts:{ confirmed:output.filter(s=>s.language_evidence?.status==="confirmed").length, unknown:output.filter(s=>s.language_evidence?.status==="unknown").length, conflict:output.filter(s=>s.language_evidence?.status==="conflict").length }, shows:output, note:"Offline join only. It does not establish live District access or authorise automated collection." };
}
function readJsonFiles(dir) {
  const files=[], walk=p=>{ for(const entry of fs.readdirSync(p,{withFileTypes:true})){ const full=path.join(p,entry.name); if(entry.isDirectory())walk(full); else if(entry.isFile()&&entry.name.endsWith(".json"))files.push(full); }};
  walk(dir); return files.sort().map(file=>JSON.parse(fs.readFileSync(file,"utf8")));
}
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const args=process.argv.slice(2), value=name=>{const i=args.indexOf(name);if(i<0||!args[i+1])throw new Error("missing required argument "+name);return args[i+1];};
  const languageReport=JSON.parse(fs.readFileSync(value("--language-report"),"utf8")), seatFinderDir=value("--seatfinder-dir"), out=value("--out");
  const report=joinLanguageRecords(languageReport,readJsonFiles(seatFinderDir));
  fs.mkdirSync(path.dirname(out),{recursive:true}); fs.writeFileSync(out,JSON.stringify(report,null,2)+"\n");
  console.log(JSON.stringify({mode:report.mode,...report.counts,output_show_count:report.output_show_count},null,2));
}
