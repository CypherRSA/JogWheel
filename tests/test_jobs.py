import unittest
from unittest.mock import patch

from jogwheel import jobs


class JobTests(unittest.TestCase):
    def setUp(self):
        with jobs._LOCK:
            jobs._JOBS.clear()

    def tearDown(self):
        with jobs._LOCK:
            jobs._JOBS.clear()

    def test_running_job_is_not_removed(self):
        job = jobs.Job()
        with jobs._LOCK:
            jobs._JOBS[job.id] = job

        with patch.object(jobs.time, "monotonic", return_value=10000):
            self.assertIs(jobs.get(job.id), job)

    def test_completed_job_is_kept_until_retention_expires(self):
        job = jobs.Job()
        job.status = "done"
        job.result = "finished"
        job.finished_at = 100
        with jobs._LOCK:
            jobs._JOBS[job.id] = job

        with patch.object(jobs.time, "monotonic", return_value=100 + jobs.JOB_RETENTION_SECONDS - 1):
            self.assertIs(jobs.get(job.id), job)

        with patch.object(jobs.time, "monotonic", return_value=100 + jobs.JOB_RETENTION_SECONDS):
            self.assertIsNone(jobs.get(job.id))

    def test_failed_job_is_removed_after_retention_expires(self):
        job = jobs.Job()
        job.status = "error"
        job.error = "Something failed"
        job.finished_at = 100
        with jobs._LOCK:
            jobs._JOBS[job.id] = job

        with patch.object(jobs.time, "monotonic", return_value=100 + jobs.JOB_RETENTION_SECONDS):
            self.assertIsNone(jobs.get(job.id))

    def test_start_returns_completed_result(self):
        job = jobs.start(lambda current: "success")
        deadline = __import__("time").monotonic() + 2

        while job.status == "running" and __import__("time").monotonic() < deadline:
            __import__("time").sleep(0.01)

        self.assertEqual(job.status, "done")
        self.assertEqual(jobs.get(job.id).result, "success")


if __name__ == "__main__":
    unittest.main()
