import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from jogwheel import config, jobs


def _wait_until(pred, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return False


class Phase3JobsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cfg_patch = mock.patch("jogwheel.platforms.config_dir", return_value=Path(self._tmp.name))
        self._cfg_patch.start()
        with jobs._LOCK:
            jobs._JOBS.clear()

    def tearDown(self):
        self._cfg_patch.stop()
        self._tmp.cleanup()

    def test_max_concurrent_downloads_default_and_clamping(self):
        self.assertEqual(config.load()["max_concurrent_downloads"], 3)
        self.assertEqual(jobs.max_concurrent_downloads(), 3)

        saved_low = config.save({"max_concurrent_downloads": 0})
        self.assertEqual(saved_low["max_concurrent_downloads"], 1)
        self.assertEqual(jobs.max_concurrent_downloads(), 1)

        saved_high = config.save({"max_concurrent_downloads": 99})
        self.assertEqual(saved_high["max_concurrent_downloads"], 8)
        self.assertEqual(jobs.max_concurrent_downloads(), 8)

        saved_bad = config.save({"max_concurrent_downloads": "not-a-number"})
        self.assertEqual(saved_bad["max_concurrent_downloads"], 3)
        self.assertEqual(jobs.max_concurrent_downloads(), 3)

    def test_download_concurrency_limit_and_queue(self):
        config.save({"max_concurrent_downloads": 2})
        lock = threading.Lock()
        active = 0
        peak = 0
        release = threading.Event()
        started_two = threading.Event()

        def worker(job):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 2:
                    started_two.set()
            release.wait(timeout=3.0)
            with lock:
                active -= 1
            return "ok"

        ids = [jobs.start(worker, kind="download").id for _ in range(4)]
        self.assertTrue(started_two.wait(timeout=3.0))
        time.sleep(0.15)
        self.assertEqual(peak, 2)
        statuses = [jobs.get(jid).to_dict()["message"] for jid in ids]
        self.assertIn("Queued", statuses)

        release.set()
        self.assertTrue(_wait_until(lambda: all(jobs.get(jid).to_dict()["status"] == "done" for jid in ids)))
        self.assertEqual(peak, 2)

    def test_cancel_queued_download_does_not_run(self):
        config.save({"max_concurrent_downloads": 1})
        blocker_started = threading.Event()
        release = threading.Event()
        queued_ran = threading.Event()

        def blocker(job):
            blocker_started.set()
            release.wait(timeout=3.0)
            return "first"

        def queued(job):
            queued_ran.set()
            return "second"

        id1 = jobs.start(blocker, kind="download").id
        self.assertTrue(blocker_started.wait(timeout=3.0))
        id2 = jobs.start(queued, kind="download").id
        self.assertTrue(_wait_until(lambda: jobs.get(id2).to_dict()["message"] == "Queued"))

        jobs.get(id2).cancel()

        self.assertTrue(_wait_until(lambda: jobs.get(id2).to_dict()["status"] == "cancelled"))
        release.set()
        self.assertTrue(_wait_until(lambda: jobs.get(id1).to_dict()["status"] == "done"))
        self.assertFalse(queued_ran.is_set())

    def test_max_finished_jobs_pruning(self):
        now = time.monotonic()
        total = jobs.MAX_FINISHED_JOBS + 15
        with jobs._LOCK:
            for i in range(total):
                j = jobs.Job()
                j.status = "done"
                j.finished_at = now - (total - i)
                jobs._JOBS[j.id] = j
            jobs._prune_expired(now)
            remaining = len(jobs._JOBS)
        self.assertEqual(remaining, jobs.MAX_FINISHED_JOBS)


if __name__ == "__main__":
    unittest.main()
