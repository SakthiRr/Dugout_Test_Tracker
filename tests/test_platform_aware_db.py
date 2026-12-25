import sqlite3
import tempfile
import unittest
from pathlib import Path

from collect_bms_history import migrate_schema, category_match_for_area, build_seat_key, build_class_sales_reports


LEGACY_SCHEMA = """
CREATE TABLE collection_runs (
  run_id TEXT PRIMARY KEY, captured_at TEXT NOT NULL, city TEXT, movie TEXT,
  platform TEXT, requested_date TEXT, dates_requested TEXT,
  shows_returned INTEGER DEFAULT 0, maps_with_summary INTEGER DEFAULT 0,
  warnings_count INTEGER DEFAULT 0
);
CREATE TABLE show_snapshots (
  run_id TEXT NOT NULL, show_id TEXT NOT NULL, show_date TEXT NOT NULL,
  platform TEXT, venue_id TEXT, venue_name TEXT, screen TEXT, starts_at TEXT,
  language TEXT, format TEXT, min_price REAL, max_price REAL, currency TEXT,
  total INTEGER, available INTEGER, booked INTEGER, unknown INTEGER,
  occupancy_pct REAL, priced_booked_seats INTEGER DEFAULT 0,
  estimated_face_value REAL, missing_booked_prices INTEGER DEFAULT 0,
  PRIMARY KEY (run_id, show_id)
);
CREATE TABLE seat_snapshots (
  run_id TEXT NOT NULL, show_id TEXT NOT NULL, seat_label TEXT NOT NULL,
  row_label TEXT, seat_number TEXT, status TEXT, area_code TEXT, area_name TEXT,
  price REAL, seat_type TEXT, PRIMARY KEY (run_id, show_id, seat_label)
);
CREATE TABLE seat_movements (
  run_id TEXT NOT NULL, show_id TEXT NOT NULL, seat_label TEXT NOT NULL,
  previous_status TEXT, current_status TEXT, movement TEXT,
  PRIMARY KEY (run_id, show_id, seat_label)
);
"""

class PlatformAwareDatabaseTests(unittest.TestCase):
    def test_fresh_schema_allows_same_show_and_seat_ids_per_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "fresh.db")
            migrate_schema(con)
            con.execute("INSERT INTO collection_runs(run_id,captured_at) VALUES('r1','2026-12-24T00:00:00Z')")
            for platform in ("bms", "district"):
                con.execute("""INSERT INTO show_snapshots
                    (run_id,show_id,show_date,platform) VALUES('r1','same-id','2026-12-24',?)""",
                    (platform,))
                seat = {"area_code":"", "area_name":"", "row":"A", "number":"1", "label":"A1"}
                seat_key = build_seat_key(seat)
                con.execute("""INSERT INTO seat_snapshots
                    (run_id,platform,show_id,seat_key,seat_label,row_label,seat_number,status)
                    VALUES('r1',?,'same-id',?,'A1','A','1','booked')""", (platform, seat_key))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM show_snapshots").fetchone()[0], 2)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM seat_snapshots").fetchone()[0], 2)
            con.execute("""INSERT INTO show_category_prices
                (run_id,platform,show_id,category_index,category_name,ticket_price)
                VALUES('r1','bms','same-id',0,'GOLD',180.0)""")
            row = con.execute("""SELECT category_name,ticket_price FROM show_category_prices
                WHERE run_id='r1' AND platform='bms' AND show_id='same-id'""").fetchone()
            self.assertEqual(row, ("GOLD", 180.0))
            show_cols = {r[1] for r in con.execute("PRAGMA table_info(show_snapshots)")}
            for column in ("language_raw", "language_normalized", "format_raw",
                           "projection_format", "cinema_experience", "screen_raw",
                           "presentation_class", "audio_technology"):
                self.assertIn(column, show_cols)
            con.close()


    def test_same_seat_label_in_different_areas_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "duplicate-labels.db")
            migrate_schema(con)
            con.execute("INSERT INTO collection_runs(run_id,captured_at) VALUES('r1','2026-12-24T00:00:00Z')")
            con.execute("""INSERT INTO show_snapshots(run_id,show_id,show_date,platform)
                VALUES('r1','show-1','2026-12-25','district')""")
            for area, status, price in (("Executive","booked",170.0),("Premium2","available",190.0)):
                key = chr(31).join(("5" if area == "Executive" else "2", area, "A", "15", "A15"))
                con.execute("""INSERT INTO seat_snapshots
                    (run_id,platform,show_id,seat_key,seat_label,row_label,seat_number,status,area_code,area_name,price)
                    VALUES('r1','district','show-1',?,'A15','A','15',?,?,?,?)""",
                    (key,status,"5" if area == "Executive" else "2",area,price))
            rows = con.execute("""SELECT seat_label,area_name,status,price FROM seat_snapshots
                WHERE run_id='r1' AND platform='district' AND show_id='show-1' ORDER BY area_name""").fetchall()
            self.assertEqual(rows, [("A15","Executive","booked",170.0),("A15","Premium2","available",190.0)])
            con.close()


    def test_schema_primary_keys_include_platform_for_all_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "keys.db")
            migrate_schema(con)
            expected = {
                "show_snapshots": ["run_id", "platform", "show_id"],
                "seat_snapshots": ["run_id", "platform", "show_id", "seat_key"],
                "seat_movements": ["run_id", "platform", "show_id", "seat_key"],
            }
            for table, wanted in expected.items():
                info = list(con.execute(f"PRAGMA table_info({table})"))
                actual = [r[1] for r in sorted([r for r in info if r[5]], key=lambda x: x[5])]
                self.assertEqual(actual, wanted, table)
            con.close()

    def test_legacy_database_migrates_and_preserves_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "legacy.db")
            con.executescript(LEGACY_SCHEMA)
            con.execute("INSERT INTO collection_runs(run_id,captured_at) VALUES('r1','2026-12-24T00:00:00Z')")
            con.execute("""INSERT INTO show_snapshots
                (run_id,show_id,show_date,platform) VALUES('r1','old-id','2026-12-24','bms')""")
            con.execute("""INSERT INTO seat_snapshots
                (run_id,show_id,seat_label,status) VALUES('r1','old-id','B2','booked')""")
            con.execute("""INSERT INTO seat_movements
                (run_id,show_id,seat_label,previous_status,current_status,movement)
                VALUES('r1','old-id','B2','available','booked','newly_booked')""")
            migrate_schema(con)
            show = con.execute("SELECT platform FROM show_snapshots WHERE show_id='old-id'").fetchone()
            seat = con.execute("SELECT platform FROM seat_snapshots WHERE show_id='old-id'").fetchone()
            movement = con.execute("SELECT platform FROM seat_movements WHERE show_id='old-id'").fetchone()
            self.assertEqual(show[0], "bms")
            self.assertEqual(seat[0], "bms")
            self.assertEqual(movement[0], "bms")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM seat_snapshots").fetchone()[0], 1)
            con.close()


    def test_seat_identity_includes_area_and_grid_position(self):
        base = {"area_code":"5","area_name":"Executive","row":"A","number":"1","label":"A1"}
        left = dict(base, grid_position=1)
        right = dict(base, grid_position=2)
        self.assertNotEqual(build_seat_key(left), build_seat_key(right))
        other_area = dict(base, area_code="2", area_name="Premium")
        self.assertNotEqual(build_seat_key(left), build_seat_key(other_area))
        other_provider_area = dict(base, provider_area_id="B")
        self.assertNotEqual(build_seat_key(left), build_seat_key(other_provider_area))

    def test_category_mapping_requires_unique_exact_evidence(self):
        categories = [
            {"code":"G1","label":"GOLD","price":200.0,"source_ids":{},"source_data":{}},
            {"code":"S1","label":"SILVER","price":150.0,"source_ids":{},"source_data":{}},
        ]
        match, method = category_match_for_area("G1", "Unrelated", categories)
        self.assertEqual(match["label"], "GOLD")
        self.assertEqual(method, "explicit_area_code")
        match, method = category_match_for_area(None, "silver", categories)
        self.assertEqual(match["label"], "SILVER")
        self.assertEqual(method, "exact_area_name")
        match, method = category_match_for_area(None, "Gold Premium", categories)
        self.assertIsNone(match)
        self.assertEqual(method, "no_verified_match")

    def test_bms_3d_category_suffix_matches_only_when_show_format_confirms_3d(self):
        categories = [
            {"code":"","label":"DIAMOND 3D","price":240.0,"source_ids":{},"source_data":{}},
            {"code":"","label":"PEARL 3D","price":90.0,"source_ids":{},"source_data":{}},
        ]
        match, method = category_match_for_area(
            "0000000001", "DIAMOND", categories, "bms", "English • MS INFVSN 3D"
        )
        self.assertEqual(match["label"], "DIAMOND 3D")
        self.assertEqual(method, "bms_3d_suffix_area_name")
        match, method = category_match_for_area(
            "0000000001", "DIAMOND", categories, "bms", "English • 2D"
        )
        self.assertIsNone(match)
        self.assertEqual(method, "no_verified_match")
        duplicate = categories + [
            {"code":"","label":"DIAMOND 3D","price":260.0,"source_ids":{},"source_data":{}}
        ]
        match, method = category_match_for_area(
            "0000000001", "DIAMOND", duplicate, "bms", "English • 3D"
        )
        self.assertIsNone(match)
        self.assertEqual(method, "ambiguous_bms_3d_suffix")

    def test_bms_3d_category_prefix_matches_only_when_show_format_confirms_3d(self):
        categories = [
            {"code":"","label":"3D EXECUTIVE","price":223.8,"source_ids":{},"source_data":{}},
            {"code":"","label":"3D SPECIAL","price":94.35,"source_ids":{},"source_data":{}},
        ]
        match, method = category_match_for_area(
            "0000000001", "EXECUTIVE", categories, "bms", "Tamil • 3D"
        )
        self.assertEqual(match["label"], "3D EXECUTIVE")
        self.assertEqual(method, "bms_3d_prefix_area_name")
        match, method = category_match_for_area(
            "0000000001", "EXECUTIVE", categories, "bms", "Tamil • 2D"
        )
        self.assertIsNone(match)
        self.assertEqual(method, "no_verified_match")
        duplicate = categories + [
            {"code":"","label":"3D EXECUTIVE","price":250.0,"source_ids":{},"source_data":{}}
        ]
        match, method = category_match_for_area(
            "0000000001", "EXECUTIVE", duplicate, "bms", "Tamil • 3D"
        )
        self.assertIsNone(match)
        self.assertEqual(method, "ambiguous_bms_3d_prefix")

    def test_category_mapping_rejects_ambiguous_names_and_codes(self):
        categories = [
            {"code":"X","label":"GOLD","price":200.0,"source_ids":{},"source_data":{}},
            {"code":"X","label":"GOLD","price":220.0,"source_ids":{},"source_data":{}},
        ]
        match, method = category_match_for_area("X", "GOLD", categories)
        self.assertIsNone(match)
        self.assertEqual(method, "ambiguous_area_code")

    def test_method_2_requires_exact_source_counts_and_seat_map_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "method2.db")
            migrate_schema(con)
            con.execute("INSERT INTO collection_runs(run_id,captured_at) VALUES('r1','2026-12-24T00:00:00Z')")
            con.execute("""INSERT INTO show_snapshots
                (run_id,show_id,show_date,platform,venue_id,venue_name,starts_at)
                VALUES('r1','show-1','2026-12-25','district','venue-1','Test Cinema','2026-12-25T10:00:00+05:30')""")
            con.execute("""INSERT INTO show_category_prices
                (run_id,platform,show_id,category_index,category_code,category_name,ticket_price,available,total)
                VALUES('r1','district','show-1',0,'A','GOLD',200,2,5)""")
            for n, status in enumerate(("booked","booked","booked","available","available"), 1):
                key = chr(31).join(("","A","GOLD","A",str(n),f"A{n}",str(n)))
                con.execute("""INSERT INTO seat_snapshots
                    (run_id,platform,show_id,seat_key,seat_label,status,area_code,area_name)
                    VALUES('r1','district','show-1',?,?,?,'A','GOLD')""",
                    (key,f"A{n}",status))
            rows, gross = build_class_sales_reports(con, "r1")
            self.assertEqual(rows[0]["mapping_status"], "verified")
            self.assertEqual(rows[0]["source_sold"], 3)
            self.assertEqual(rows[0]["gross"], 600.0)
            self.assertEqual(gross[0]["verified_sold_seats"], 3)
            con.execute("UPDATE show_category_prices SET available=1 WHERE run_id='r1'")
            rows, gross = build_class_sales_reports(con, "r1")
            self.assertEqual(rows[0]["mapping_status"], "unverified")
            self.assertEqual(rows[0]["verification_reason"], "source_available_does_not_match_seat_map")
            self.assertEqual(gross, [])
            con.close()

    def test_category_evidence_columns_migrate_existing_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "old_categories.db")
            con.executescript("""
              CREATE TABLE collection_runs(run_id TEXT PRIMARY KEY,captured_at TEXT NOT NULL);
              CREATE TABLE show_snapshots(run_id TEXT NOT NULL,show_id TEXT NOT NULL,show_date TEXT NOT NULL,
                platform TEXT,venue_id TEXT,venue_name TEXT,screen TEXT,starts_at TEXT,language TEXT,format TEXT,
                min_price REAL,max_price REAL,currency TEXT,total INTEGER,available INTEGER,booked INTEGER,
                unknown INTEGER,occupancy_pct REAL,priced_booked_seats INTEGER,estimated_face_value REAL,
                missing_booked_prices INTEGER,PRIMARY KEY(run_id,platform,show_id));
              CREATE TABLE seat_snapshots(run_id TEXT NOT NULL,platform TEXT NOT NULL,show_id TEXT NOT NULL,
                seat_label TEXT NOT NULL,row_label TEXT,seat_number TEXT,status TEXT,area_code TEXT,area_name TEXT,
                price REAL,seat_type TEXT,PRIMARY KEY(run_id,platform,show_id,seat_label));
              CREATE TABLE seat_movements(run_id TEXT NOT NULL,platform TEXT NOT NULL,show_id TEXT NOT NULL,
                seat_label TEXT NOT NULL,previous_status TEXT,current_status TEXT,movement TEXT,
                PRIMARY KEY(run_id,platform,show_id,seat_label));
              CREATE TABLE show_category_prices(run_id TEXT NOT NULL,platform TEXT NOT NULL,show_id TEXT NOT NULL,
                category_index INTEGER NOT NULL,category_code TEXT,category_name TEXT,ticket_price REAL,
                currency TEXT,available INTEGER,total INTEGER,availability TEXT,
                PRIMARY KEY(run_id,platform,show_id,category_index));
            """)
            migrate_schema(con)
            cols = {r[1] for r in con.execute("PRAGMA table_info(show_category_prices)")}
            self.assertIn("source_ids", cols)
            self.assertIn("source_data", cols)
            seat_cols = {r[1] for r in con.execute("PRAGMA table_info(seat_snapshots)")}
            self.assertIn("provider_area_id", seat_cols)
            con.close()

    def test_screening_attribute_normalization_keeps_dimensions_separate(self):
        from collect_bms_history import normalize_screening_attributes
        got = normalize_screening_attributes("3D Dolby Atmos", "Tamil", "IMAX Auditorium")
        self.assertEqual(got["language_normalized"], "Tamil")
        self.assertEqual(got["projection_format"], "3D")
        self.assertEqual(got["cinema_experience"], "IMAX")
        self.assertEqual(got["audio_technology"], "Dolby Atmos")
        self.assertEqual(got["presentation_class"], "Unknown")
        self.assertEqual(got["format_raw"], "3D Dolby Atmos")
        self.assertEqual(got["screen_raw"], "IMAX Auditorium")

    def test_missing_screening_metadata_is_not_guessed_as_standard(self):
        from collect_bms_history import normalize_screening_attributes
        got = normalize_screening_attributes("", "")
        self.assertEqual(got["language_normalized"], "Unknown")
        self.assertEqual(got["projection_format"], "Unknown")
        self.assertEqual(got["cinema_experience"], "Unknown")
        self.assertEqual(got["presentation_class"], "Unknown")
        self.assertEqual(got["audio_technology"], "Unknown")

    def test_recognizes_premium_experience_aliases(self):
        from collect_bms_history import normalize_screening_attributes
        pxl = normalize_screening_attributes("P[XL] 2D", "Tamil")
        self.assertEqual(pxl["cinema_experience"], "P[XL]")
        self.assertEqual(pxl["projection_format"], "2D")
        epiq = normalize_screening_attributes("EPIQ", "Tamil")
        self.assertEqual(epiq["cinema_experience"], "EPIQ")

    def test_experience_without_projection_does_not_infer_3d(self):
        from collect_bms_history import normalize_screening_attributes
        got = normalize_screening_attributes("4DX", "English")
        self.assertEqual(got["projection_format"], "Unknown")
        self.assertEqual(got["cinema_experience"], "4DX")

if __name__ == "__main__":
    unittest.main()
