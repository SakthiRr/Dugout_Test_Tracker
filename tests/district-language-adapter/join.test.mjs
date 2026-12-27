import test from "node:test";
import assert from "node:assert/strict";
import { joinLanguageRecords } from "../../scripts/join_district_language_seatfinder.mjs";
const languageReport={sessions:[
 {cinema_id:"1023314",provider_id:"1707",session_id:"22265",language:"Hindi",fmtGrpId:"hindi-group",evidence:"confirmed_group_session"},
 {cinema_id:"1023314",provider_id:"1707",session_id:"22257",language:"Hindi",fmtGrpId:"hindi-group",evidence:"confirmed_group_session"},
 {cinema_id:"5059",provider_id:"78226",session_id:"35478",language:"",fmtGrpId:"one",evidence:"conflicting_language_group",language_candidates:["Tamil","Telugu"]}
]};
const show=(session_id,cinema_id="1023314",provider_id="1707")=>({platform:"district",show_id:"fixture",language:"",refs:{session_id,cinema_id,provider_id}});
test("confirms only exact cinema, session and provider match",()=>{const r=joinLanguageRecords(languageReport,[{data:{shows:[show("22265")]}}]);assert.equal(r.counts.confirmed,1);assert.equal(r.shows[0].language,"Hindi");assert.deepEqual(r.shows[0].language_evidence.matched_by,["cinema_id","session_id","provider_id"]);});
test("does not match session ID alone when cinema differs",()=>{const r=joinLanguageRecords(languageReport,[{data:{shows:[show("22265","999999")]}}]);assert.equal(r.counts.unknown,1);});
test("flags conflicting language group attribution",()=>{const r=joinLanguageRecords(languageReport,[{data:{shows:[show("35478","5059","78226")]}}]);assert.equal(r.counts.conflict,1);assert.equal(r.shows[0].language,"");assert.deepEqual(r.shows[0].language_evidence.candidates.sort(),["Tamil","Telugu"]);});
test("flags disagreement with an explicit SeatFinder language",()=>{const s=show("22265");s.language="Tamil";const r=joinLanguageRecords(languageReport,[{data:{shows:[s]}}]);assert.equal(r.counts.conflict,1);assert.equal(r.shows[0].language,"");});
test("keeps unmatched show as unknown",()=>{const r=joinLanguageRecords(languageReport,[{data:{shows:[show("no-match")]}}]);assert.equal(r.counts.unknown,1);assert.equal(r.shows[0].language_evidence.reason,"no_exact_session_match");});
