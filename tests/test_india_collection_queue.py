import unittest

from scripts.build_india_collection_queue import build_jobs, chunk_jobs


class IndiaQueueTests(unittest.TestCase):
    def setUp(self):
        self.movies = {"movies": [
            {"movie_key": "film-a", "title": "Film A", "enabled": True,
             "provider_movie_ids": {"district": "123"}},
            {"movie_key": "film-b", "title": "Film B", "enabled": False},
        ]}
        self.targets = {"targets": [
            {"state": "Tamil Nadu", "city": "Chennai", "enabled": True},
            {"state": "Kerala", "city": "Kochi", "enabled": True},
            {"state": "Karnataka", "city": "Bengaluru", "enabled": False},
        ]}

    def test_cartesian_queue_and_provider_id(self):
        jobs = build_jobs(self.movies, self.targets,
                          ["2026-12-29", "2026-12-28", "2026-12-28"],
                          ["district", "bms"])
        self.assertEqual(len(jobs), 8)
        self.assertEqual(jobs[0]["date"], "2026-12-28")
        district = next(x for x in jobs if x["platform"] == "district")
        self.assertEqual(district["provider_movie_id"], "123")
        self.assertEqual({x["city"] for x in jobs}, {"Chennai", "Kochi"})

    def test_both_expands_to_individual_provider_jobs(self):
        jobs = build_jobs(self.movies, self.targets, ["2026-12-28"], ["both"])
        self.assertEqual({x["platform"] for x in jobs}, {"bms", "district"})
        self.assertEqual(len(jobs), 4)

    def test_disabled_entries_are_excluded(self):
        jobs = build_jobs(self.movies, self.targets, ["2026-12-28"], ["bms"])
        self.assertEqual(len(jobs), 2)

    def test_deterministic_unique_job_ids(self):
        a = build_jobs(self.movies, self.targets, ["2026-12-28"], ["bms"])
        b = build_jobs(self.movies, self.targets, ["2026-12-28"], ["bms"])
        self.assertEqual([x["job_id"] for x in a], [x["job_id"] for x in b])
        self.assertEqual(len({x["job_id"] for x in a}), len(a))

    def test_batches_are_bounded(self):
        jobs = build_jobs(self.movies, self.targets, ["2026-12-28"], ["bms", "district"])
        batches = chunk_jobs(jobs, 3)
        self.assertEqual([x["job_count"] for x in batches], [3, 1])

    def test_india_coverage_registry_is_explicit_and_conservative(self):
        from pathlib import Path
        import json

        registry = json.loads(Path("config/india_collection_targets.json").read_text())
        self.assertEqual(len(registry["jurisdictions"]), 36)
        self.assertEqual(len(registry["targets"]), 81)
        enabled = [x for x in registry["targets"] if x.get("enabled")]
        self.assertEqual(len(enabled), 38)
        self.assertIn("Chennai", {x["city"] for x in enabled})
        self.assertTrue(all(x["state"] == "Tamil Nadu" for x in enabled))
        self.assertTrue(all(x["coverage_status"] == "candidate_pending_provider_validation"
                            for x in registry["targets"] if not x.get("enabled")))
        self.assertIn("NOT a complete cinema-city directory", registry["coverage_note"])
        district_verified = [x for x in registry["targets"]
                            if x.get("provider_coverage", {}).get("district", {}).get("status") == "showtimes_verified"]
        self.assertEqual(len(district_verified), 20)
        self.assertTrue(all(x["provider_coverage"]["district"]["completeness"] == "partial_or_unverified"
                            for x in district_verified))
        self.assertTrue(all(x["provider_coverage"]["bms"]["status"] == "not_verified"
                            for x in district_verified))

    def test_state_filter_limits_queue_to_requested_state(self):
        jobs = build_jobs(self.movies, self.targets, ["2026-12-28"], ["both"],
                          ["Tamil Nadu"])
        self.assertEqual({x["city"] for x in jobs}, {"Chennai"})
        self.assertEqual(len(jobs), 76)

    def test_invalid_date_rejected(self):
        with self.assertRaises(ValueError):
            build_jobs(self.movies, self.targets, ["not-a-date"], ["bms"])


if __name__ == "__main__":
    unittest.main()
