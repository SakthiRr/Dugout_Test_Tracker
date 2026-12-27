import unittest

from scripts.run_india_collection_queue import (
    collector_command, flatten_jobs, run_queue,
)


class IndiaQueueRunnerTests(unittest.TestCase):
    def setUp(self):
        self.queue = {"job_count": 2, "batches": [
            {"jobs": [
                {"job_id": "a1", "movie": "Film A", "city": "Chennai",
                 "date": "2026-12-29", "platform": "bms"},
                {"job_id": "a2", "movie": "Film A", "city": "Chennai",
                 "date": "2026-12-29", "platform": "district"},
            ]}
        ]}

    def test_flatten_and_limit(self):
        self.assertEqual(len(flatten_jobs(self.queue)), 2)
        self.assertEqual([x["job_id"] for x in flatten_jobs(self.queue, 1)], ["a1"])

    def test_duplicate_job_id_rejected(self):
        broken = {"batches": [{"jobs": [self.queue["batches"][0]["jobs"][0],
                                           self.queue["batches"][0]["jobs"][0]]}]}
        with self.assertRaises(ValueError):
            flatten_jobs(broken)

    def test_combined_both_platforms_are_passed_unchanged(self):
        job = {"job_id": "both1", "movie": "Film A", "city": "Chennai", "date": "2026-12-29", "platform": "both"}
        command = collector_command(job, "collector.py", "out", "db.sqlite3")
        self.assertEqual(command[command.index("--platform") + 1], "both")
        result = run_queue({"job_count": 1, "batches": [{"jobs": [job]}]}, "collector.py", "out", "db.sqlite3", False)
        self.assertEqual(result["planned_count"], 1)

    def test_live_execution_refuses_empty_queue(self):
        with self.assertRaisesRegex(ValueError, "zero enabled jobs"):
            run_queue({"job_count": 0, "batches": []}, "collector.py", "out", "db.sqlite3", True)

    def test_invalid_platform_rejected(self):
        broken = {"batches": [{"jobs": [{**self.queue["batches"][0]["jobs"][0],
                                           "platform": "unknown"}]}]}
        with self.assertRaises(ValueError):
            flatten_jobs(broken)

    def test_dry_run_does_not_execute_collector(self):
        result = run_queue(self.queue, "scripts/collect_bms_history.py",
                           "output/india_jobs", "data/tracker.sqlite3", False)
        self.assertEqual(result["planned_count"], 2)
        self.assertEqual(result["failed_count"], 0)
        self.assertEqual(result["results"][0]["command"][-4:],
                         ["--output", "output/india_jobs/a1",
                          "--database", "data/tracker.sqlite3"])

    def test_command_preserves_job_dimensions(self):
        command = collector_command(self.queue["batches"][0]["jobs"][1],
                                    "collector.py", "out", "db.sqlite3")
        self.assertIn("district", command)
        self.assertIn("Chennai", command)
        self.assertIn("2026-12-29", command)


if __name__ == "__main__":
    unittest.main()
