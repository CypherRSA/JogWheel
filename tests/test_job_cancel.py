import sys, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent))

from jogwheel import jobs


def wait_for(job, secs=5):
    end = time.time() + secs
    while job.status == "running" and time.time() < end:
        time.sleep(0.01)


class Cancel(unittest.TestCase):
    def test_cancel_stops_a_running_job(self):
        def work(job):
            for i in range(10_000):
                job.check()
                job.update(i, 10_000, "x")
                time.sleep(0.005)
        j = jobs.start(work, kind="setsorter")
        time.sleep(0.05)
        self.assertIn(j, jobs.running("setsorter"))
        self.assertNotIn(j, jobs.running("export"))
        j.cancel()
        wait_for(j)
        self.assertEqual(j.status, "cancelled")
        self.assertNotIn(j, jobs.running())
        st = j.to_status()
        self.assertEqual(st["kind"], "setsorter")
        self.assertTrue(st["cancel_requested"])
        self.assertIn("elapsed", st)

    def test_to_dict_keeps_its_original_shape(self):
        j = jobs.start(lambda job: "ok")
        wait_for(j)
        self.assertEqual(sorted(j.to_dict()), ["done", "error", "id", "message", "result", "status", "total"])
        self.assertEqual(j.to_dict()["result"], "ok")

    def test_errors_and_pruning_still_work(self):
        def boom(job):
            raise ValueError("nope")
        j = jobs.start(boom)
        wait_for(j)
        self.assertEqual((j.status, j.error), ("error", "nope"))
        with mock.patch.object(jobs, "JOB_RETENTION_SECONDS", 0):
            self.assertIsNone(jobs.get(j.id))

    def test_detail_is_reported(self):
        def work(job):
            job.detail = {"stage": "analysing", "found": 3}
            time.sleep(0.2)
        j = jobs.start(work)
        time.sleep(0.05)
        self.assertEqual(j.to_status()["detail"]["stage"], "analysing")
        wait_for(j)


if __name__ == "__main__":
    unittest.main()
