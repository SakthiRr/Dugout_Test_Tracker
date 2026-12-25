import json
import tempfile
import unittest
from pathlib import Path

from scripts.collect_bms_history import (
    load_source_metadata,
    normalize_language_label,
    normalize_screening_attributes,
    source_metadata_for_show,
)


class ScreeningMetadataTests(unittest.TestCase):
    def test_bms_infinity_vision_abbreviation(self):
        result = normalize_screening_attributes("Tamil • MS INFVSN 3D | PARADISE", "Tamil")
        self.assertEqual(result["projection_format"], "3D")
        self.assertEqual(result["cinema_experience"], "Infinity Vision")
        self.assertEqual(result["language_normalized"], "Tamil")

    def test_multiple_experience_and_audio_dimensions(self):
        result = normalize_screening_attributes("English • MS INFVSN EPIQ 3D", "English", "4K DOLBY ATMOS")
        self.assertEqual(result["projection_format"], "3D")
        self.assertEqual(result["cinema_experience"], "EPIQ")
        self.assertEqual(result["audio_technology"], "Dolby Atmos")

    def test_district_experience_and_audio_from_auditorium_label(self):
        result = normalize_screening_attributes("3D | MS INFINITY VISION", "", "SCREEN 1 4K RGB LASER DOLBY ATMOS")
        self.assertEqual(result["projection_format"], "3D")
        self.assertEqual(result["cinema_experience"], "Infinity Vision")
        self.assertEqual(result["audio_technology"], "Dolby Atmos")
        self.assertEqual(result["language_normalized"], "Unknown")

    def test_subtitle_language_requires_exact_known_label(self):
        self.assertEqual(normalize_language_label("English"), "English")
        self.assertEqual(normalize_language_label(" Subtitle language: Tamil "), "Tamil")
        self.assertEqual(normalize_language_label("4K DOLBY 7.1"), "Unknown")
        self.assertEqual(normalize_language_label("ATMOS X RGB"), "Unknown")

    def test_missing_subtitle_is_unknown_not_english(self):
        result = normalize_screening_attributes("Tamil 3D", "Tamil", "", "")
        self.assertEqual(result["subtitle_language_normalized"], "Unknown")
        self.assertEqual(result["subtitle_language_raw"], "")

    def test_bms_bottom_sheet_diagnostic_is_joined_by_venue_and_session(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            raw = {
                "venue_code": "PVPZ",
                "session_id": "42919",
                "raw_show": {
                    "customGestureCTA": {"additionalData": {"bottomSheetData": {"widgets": [
                        {"variableData": {"format": "English • MS INFVSN 3D",
                                          "subtitleLang": "Subtitle language:",
                                          "subtitleText": "English"}}
                    ]}}}
                }
            }
            (root / "bms_categories.jsonl").write_text(json.dumps(raw) + "\\n", encoding="utf-8")
            index = load_source_metadata(root)
            show = {"platform": "bms", "refs": {"venue_code": "PVPZ", "session_id": "42919"}}
            result = source_metadata_for_show(show, index)
            self.assertEqual(result["format_raw"], "English • MS INFVSN 3D")
            self.assertEqual(result["subtitle_raw"], "English")

    def test_district_diagnostic_is_joined_by_cinema_and_session(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            raw = {
                "cinema_id": "1020774", "session_id": "82645",
                "audi_raw": "SCREEN 1 4K DOLBY ATMOS", "screen_format_raw": "MS INFINITY VISION 3D",
                "premium_label_raw": "ATMOS", "subtitle_raw": "",
                "language_candidates": {}
            }
            (root / "district_showtime_raw.jsonl").write_text(json.dumps(raw) + "\\n", encoding="utf-8")
            index = load_source_metadata(root)
            show = {"platform": "district", "refs": {"cinema_id": "1020774", "session_id": "82645"}}
            result = source_metadata_for_show(show, index)
            self.assertEqual(result["audi_raw"], "SCREEN 1 4K DOLBY ATMOS")
            self.assertEqual(result["screen_format_raw"], "MS INFINITY VISION 3D")


if __name__ == "__main__":
    unittest.main()
