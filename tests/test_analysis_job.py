import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import mk
from jogwheel import jobs, server
from jogwheel.core import analysis


class AnalysisJob(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.music = t / "music"; self.music.mkdir()
        self.names = [f"song{i}" for i in range(6)]
        for n in self.names:
            (self.music / f"{n}.mp3").write_bytes(b"0")
        self.saves, self.detail_seen, self.on_build = [], [], None
        keys = ["8A", "9A", "10A", "11A", "12A", "1A"]

        def build(path, cache, tags=None):
            self.detail_seen.append(dict(self.job.detail))
            if self.on_build:
                self.on_build(path)
            i = self.names.index(Path(path).stem)
            return mk(Path(path).stem, keys[i], 120 + i, i / 5, str(path))

        self.job = jobs.Job()
        self.patches = [
            mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(t / "c"), "APPDATA": str(t / "c")}),
            mock.patch.object(analysis, "read_tags", return_value={"key": None, "bpm": None, "title": None,
                                                                   "artist": None, "duration": 1}),
            mock.patch.object(analysis, "needs_audio", side_effect=lambda p, c, tags=None: Path(p).stem in
                              ("song0", "song1", "song2", "song3")),  # two are 'remembered'
            mock.patch.object(analysis, "build_track", side_effect=build),
            mock.patch.object(analysis, "load_cache", return_value={}),
            mock.patch.object(analysis, "save_cache", side_effect=lambda c: self.saves.append(1)),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_reports_what_is_remembered_versus_new(self):
        view = server._analyse_job(self.job, str(self.music))
        first = self.detail_seen[0]
        self.assertEqual((first["found"], first["known"], first["new"]), (6, 2, 4))
        self.assertEqual(first["stage"], "analysing")
        self.assertEqual(len(view["rows"]) + len(view["aside"]), 6)
        self.assertEqual(self.job.detail["stage"], "ordering")
        self.assertTrue(self.saves)

    def test_cancel_keeps_progress_and_leaves_the_set_alone(self):
        before = (list(server.S.seq), list(server.S.aside))

        def cancel_on_third(path):
            if Path(path).stem == "song2":
                self.job.cancel()
        self.on_build = cancel_on_third
        with self.assertRaises(jobs.Cancelled):
            server._analyse_job(self.job, str(self.music))
        self.assertTrue(self.saves, "analysed tracks must be saved so the next run resumes")
        self.assertEqual((server.S.seq, server.S.aside), before)

    def test_eta_ignores_the_slow_first_track(self):
        self.assertIsNone(server._eta([], 5))
        self.assertEqual(server._eta([10], 3), 30)
        self.assertEqual(server._eta([100, 2, 4], 5), 15)   # first sample (engine load) left out
        self.assertEqual(server._eta([1, 2], 0), 0)


if __name__ == "__main__":
    unittest.main()
