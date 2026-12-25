import unittest

from scripts.collect_bms_history import normalize_language_label, normalize_screening_attributes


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


if __name__ == "__main__":
    unittest.main()
