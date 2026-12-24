import sqlite3
import tempfile
import unittest
from pathlib import Path

from collect_bms_history import migrate_schema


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
                con.execute("""INSERT INTO seat_snapshots
                    (run_id,platform,show_id,seat_label,status)
                    VALUES('r1',?,'same-id','A1','booked')""", (platform,))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM show_snapshots").fetchone()[0], 2)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM seat_snapshots").fetchone()[0], 2)
            con.execute("""INSERT INTO show_category_prices
                (run_id,platform,show_id,category_index,category_name,ticket_price)
                VALUES('r1','bms','same-id',0,'GOLD',180.0)""")
            row = con.execute("""SELECT category_name,ticket_price FROM show_category_prices
                WHERE run_id='r1' AND platform='bms' AND show_id='same-id'""").fetchone()
            self.assertEqual(row, ("GOLD", 180.0))
            con.close()


    def test_schema_primary_keys_include_platform_for_all_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = sqlite3.connect(Path(tmp) / "keys.db")
            migrate_schema(con)
            expected = {
                "show_snapshots": ["run_id", "platform", "show_id"],
                "seat_snapshots": ["run_id", "platform", "show_id", "seat_label"],
                "seat_movements": ["run_id", "platform", "show_id", "seat_label"],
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

if __name__ == "__main__":
    unittest.main()
