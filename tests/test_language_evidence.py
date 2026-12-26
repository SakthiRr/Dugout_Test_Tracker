import sqlite3
import unittest

from language_evidence import (
    build_language_evidence, ensure_language_evidence_schema,
    export_language_evidence, save_language_evidence,
)


class LanguageEvidenceTests(unittest.TestCase):
    def test_catalogue_languages_are_not_counted_as_showtime_languages(self):
        payload = {"data": {"movie": {"languages": ["English", "Tamil", "Telugu"]}}}
        rows = build_language_evidence(payload, [], [], collection_complete=True)
        by_language = {row["language"]: row for row in rows}
        self.assertTrue(by_language["Telugu"]["catalogue_listed"])
        self.assertEqual(by_language["Telugu"]["showtime_session_count"], 0)
        self.assertEqual(by_language["Telugu"]["status"], "not_listed_for_city_date")

    def test_only_explicit_session_language_confirms_a_screening_language(self):
        payload = {"data": {"movie": {"languages": ["English", "Tamil", "Telugu"]}}}
        discovered = [
            {"platform": "district", "show_id": "s1", "language": "Tamil"},
            {"platform": "district", "show_id": "s2", "language": "English"},
        ]
        rows = build_language_evidence(payload, discovered, [], collection_complete=True)
        by_language = {row["language"]: row for row in rows}
        self.assertEqual(by_language["Tamil"]["status"], "confirmed_sessions")
        self.assertEqual(by_language["Tamil"]["showtime_session_count"], 1)
        self.assertEqual(by_language["Telugu"]["status"], "not_listed_for_city_date")

    def test_incomplete_collection_does_not_turn_missing_language_into_zero(self):
        payload = {"data": {"movie": {"languages": ["Telugu"]}}}
        rows = build_language_evidence(payload, [], [], collection_complete=False)
        self.assertEqual(rows[0]["status"], "unknown")

    def test_no_movie_level_metadata_is_not_guessed_from_show_records(self):
        payload = {"data": {"shows": [{"language": "Telugu"}]}}
        rows = build_language_evidence(payload, [], [
            {"platform": "district", "show_id": "s1", "language": "Telugu"}
        ], collection_complete=True)
        self.assertEqual(rows[0]["language"], "Telugu")
        self.assertFalse(rows[0]["catalogue_listed"])
        self.assertEqual(rows[0]["status"], "confirmed_sessions")

    def test_language_evidence_persists_and_exports(self):
        con = sqlite3.connect(":memory:")
        ensure_language_evidence_schema(con)
        rows = build_language_evidence(
            {"movie": {"languages": ["Tamil", "Telugu"]}},
            [{"platform": "district", "show_id": "s1", "language": "Tamil"}],
            [], True,
        )
        save_language_evidence(con, "run1", "district", "Chennai", "Film", "2026-12-26", rows)
        exported = export_language_evidence(con, "run1")
        by_language = {row["language"]: row for row in exported}
        self.assertEqual(by_language["Tamil"]["status"], "confirmed_sessions")
        self.assertEqual(by_language["Telugu"]["status"], "not_listed_for_city_date")
        self.assertEqual(by_language["Telugu"]["showtime_session_count"], 0)
        con.close()


if __name__ == "__main__":
    unittest.main()
