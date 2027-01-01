import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

import numpy as np

from helpers import mk
from jogwheel import server
from jogwheel.core import analysis, keydetect, ordering
from jogwheel.core.keys import CAMELOT_MAJOR, CAMELOT_MINOR
from synth_dance import make_track

import keycheck

SR = 22050
S = ordering.Settings()


def truth_of(tonic, mode):
    return f"{(CAMELOT_MINOR if mode == 'minor' else CAMELOT_MAJOR)[tonic]}{'A' if mode == 'minor' else 'B'}"


class Helpers(unittest.TestCase):
    def test_compatible_follows_the_camelot_wheel(self):
        self.assertTrue(keydetect.compatible("8A", "8A"))
        self.assertTrue(keydetect.compatible("8A", "9A"))
        self.assertTrue(keydetect.compatible("8A", "7A"))
        self.assertTrue(keydetect.compatible("8A", "8B"))      # relative major/minor
        self.assertTrue(keydetect.compatible("12A", "1A"))     # the wheel wraps round
        self.assertFalse(keydetect.compatible("8A", "9B"))     # diagonal
        self.assertFalse(keydetect.compatible("8A", "10A"))
        self.assertFalse(keydetect.compatible("8A", "3B"))

    def test_every_key_has_its_own_camelot_code(self):
        codes = {keydetect.camelot_of(k) for k in range(24)}
        self.assertEqual(len(codes), 24)
        self.assertEqual(keydetect.camelot_of(0), "8B")        # C major
        self.assertEqual(keydetect.camelot_of(9 + 12), "8A")   # A minor

    def test_an_ideal_chroma_picks_its_own_key(self):
        for k in range(24):
            major = k < 12
            chroma = np.roll(keydetect.DANCE_MAJOR if major else keydetect.DANCE_MINOR, k % 12)
            best = int(np.argmax(keydetect.scores(chroma)))
            self.assertEqual(keydetect.camelot_of(best), keydetect.camelot_of(k), k)


class DetectKey(unittest.TestCase):
    def test_harsh_synthetic_dance_tracks_rarely_clash(self):
        exact = mixable = 0
        n = 12
        for tonic in range(n):
            mode = "minor" if tonic % 2 else "major"
            y, _ = make_track(tonic, mode, seed=7, seconds=25)
            r = keydetect.detect_key(y, SR)
            tr = truth_of(tonic, mode)
            exact += r["key"] == tr
            mixable += keydetect.compatible(tr, r["key"])
        self.assertGreaterEqual(mixable, 10, f"only {mixable}/{n} mix-compatible")
        self.assertGreaterEqual(exact, 6, f"only {exact}/{n} exact")

    def test_tuning_offset_is_measured(self):
        y, _ = make_track(2, "minor", seed=3, seconds=25, detune_cents=30.0)
        self.assertAlmostEqual(keydetect.detect_key(y, SR)["tuning"], 30.0, delta=18.0)
        y, _ = make_track(2, "minor", seed=3, seconds=25, detune_cents=-25.0)
        self.assertAlmostEqual(keydetect.detect_key(y, SR)["tuning"], -25.0, delta=18.0)

    def test_result_shape_and_json_safety(self):
        y, _ = make_track(5, "major", seed=1, seconds=20)
        r = keydetect.detect_key(y, SR)
        self.assertEqual(set(r), {"key", "conf", "alts", "stability", "tuning", "engine"})
        self.assertTrue(0.0 <= r["conf"] <= 1.0)
        self.assertEqual(r["alts"][0][0], r["key"])
        self.assertLessEqual(len(r["alts"]), 3)
        json.dumps(r)  # goes straight into the cache file

    def test_same_input_gives_the_same_answer(self):
        y, _ = make_track(4, "minor", seed=2, seconds=20)
        self.assertEqual(keydetect.detect_key(y, SR), keydetect.detect_key(y, SR))

    def test_nothing_tonal_means_no_answer_or_no_confidence(self):
        self.assertIsNone(keydetect.detect_key(np.zeros(SR * 20, dtype=np.float32), SR))
        noise = (np.random.default_rng(1).standard_normal(SR * 30) * 0.1).astype(np.float32)
        r = keydetect.detect_key(noise, SR)
        self.assertTrue(r is None or r["conf"] < ordering.KEY_UNSURE_BELOW, r)

    def test_bad_input_never_crashes(self):
        t = np.arange(SR * 20) / SR
        tone = np.sin(2 * np.pi * 220 * t)
        with_nan = np.where(np.arange(len(t)) % 5000 == 0, np.nan, tone).astype(np.float32)
        for name, y in {"nan": with_nan, "stereo": np.vstack([tone, tone]).astype(np.float32),
                        "stereo T": np.vstack([tone, tone]).T.astype(np.float32),
                        "short": tone[:SR].astype(np.float32), "int16": (tone * 20000).astype(np.int16)}.items():
            r = keydetect.detect_key(y, SR)
            self.assertIsNotNone(r, name)


class AnalysisIntegration(unittest.TestCase):
    def test_new_detector_is_used_and_old_one_is_the_fallback(self):
        y = np.zeros(10, dtype=np.float32)
        good = {"key": "8A", "conf": 0.9, "alts": [("8A", 0.9), ("9A", 0.05)], "tuning": 3.0, "stability": 1.0}
        with patch.object(keydetect, "detect_key", return_value=good):
            r = analysis.estimate_key(y, SR)
        self.assertEqual((r["key"], r["key_conf"], r["key_v"], r["key_engine"]), ("8A", 0.9, analysis.KEY_VERSION, "v2"))
        with patch.object(keydetect, "detect_key", side_effect=RuntimeError("boom")), \
                patch.object(analysis, "classic_key", return_value="3B"):
            r = analysis.estimate_key(y, SR)
        self.assertEqual((r["key"], r["key_conf"], r["key_engine"]), ("3B", analysis.FALLBACK_KEY_CONF, "classic"))
        with patch.object(keydetect, "detect_key", return_value=None), \
                patch.object(analysis, "classic_key", return_value="3B"):
            self.assertEqual(analysis.estimate_key(y, SR)["key_engine"], "classic")

    def test_off_switch_forces_the_old_detector(self):
        y = np.zeros(10, dtype=np.float32)
        with patch.dict("os.environ", {"JOGWHEEL_KEY_ENGINE": "classic"}), \
                patch.object(keydetect, "detect_key") as new_detector, \
                patch.object(analysis, "classic_key", return_value="3B"):
            r = analysis.estimate_key(y, SR)
        new_detector.assert_not_called()
        self.assertEqual((r["key"], r["key_engine"]), ("3B", "classic"))

    def _track_file(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        f = Path(d.name) / "song.mp3"
        f.write_bytes(b"0")
        return f

    def _tags(self, key=None):
        return {"key": key, "bpm": None, "title": "Song", "artist": "A", "duration": 100}

    def _entry(self, **extra):
        return {"key": "9A", "bpm": 118.0, "rms": 0.1, "centroid": 1000.0, "onset": 1.0, **extra}

    def test_keys_from_the_old_detector_are_refreshed_once(self):
        f = self._track_file()
        cache = {analysis._cache_key(f): self._entry()}  # no key_v: written by the old detector
        self.assertTrue(analysis.needs_audio(f, cache, self._tags()))
        fresh = {"key": "8B", "key_conf": 0.9, "key_alts": [["8B", 0.9]], "key_v": analysis.KEY_VERSION}
        with patch.object(analysis, "analyse_audio", return_value=fresh) as aa:
            t = analysis.build_track(f, cache, self._tags())
        aa.assert_called_once_with(f, True, False)  # key only: the BPM is already known
        self.assertEqual((t["key"], t["key_src"], t["key_conf"]), ("8B", "detected", 0.9))
        self.assertFalse(analysis.needs_audio(f, cache, self._tags()))
        with patch.object(analysis, "analyse_audio") as aa:
            analysis.build_track(f, cache, self._tags())
        aa.assert_not_called()

    def test_keys_from_file_tags_are_never_overridden_or_refreshed(self):
        f = self._track_file()
        cache = {analysis._cache_key(f): self._entry()}
        self.assertFalse(analysis.needs_audio(f, cache, self._tags(key="5A")))
        with patch.object(analysis, "analyse_audio") as aa:
            t = analysis.build_track(f, cache, self._tags(key="5A"))
        aa.assert_not_called()
        self.assertEqual((t["key"], t["key_src"], t["key_conf"]), ("5A", "tag", 1.0))

    def test_old_cache_entries_get_a_modest_confidence(self):
        f = self._track_file()
        cache = {analysis._cache_key(f): self._entry(key_v=analysis.KEY_VERSION)}
        entry = cache[analysis._cache_key(f)]
        entry.pop("key_conf", None)
        t = analysis.build_track(f, cache, self._tags())
        self.assertEqual(t["key_conf"], analysis.FALLBACK_KEY_CONF)


class OrderingWithConfidence(unittest.TestCase):
    def setUp(self):
        self.a = mk("a", "8A", 120, 0.5)
        self.clash = mk("b", "3B", 120, 0.5)

    def test_a_confident_clash_is_still_flagged(self):
        self.a["key_conf"], self.clash["key_conf"] = 0.9, 0.9
        info = ordering.transition_info(self.a, self.clash, S)
        self.assertTrue(info["bad"])

    def test_a_shaky_key_never_flags_or_evicts_a_track(self):
        self.a["key_conf"], self.clash["key_conf"] = 0.9, 0.3
        info = ordering.transition_info(self.a, self.clash, S)
        self.assertFalse(info["bad"])
        self.assertIn("key unsure, check by ear", info["notes"])
        seq, aside = ordering.auto_build([self.a, self.clash, mk("c", "9A", 121, 0.7)], "up", S)
        self.assertEqual(aside, [])

    def test_a_shaky_key_costs_less_than_a_confident_one(self):
        self.a["key_conf"], self.clash["key_conf"] = 0.9, 0.9
        sure = ordering.transition_info(self.a, self.clash, S)["cost"]
        self.clash["key_conf"] = 0.3
        self.assertLess(ordering.transition_info(self.a, self.clash, S)["cost"], sure)

    def test_tracks_without_a_confidence_behave_exactly_as_before(self):
        self.assertTrue(ordering.transition_info(self.a, self.clash, S)["bad"])
        self.a["key_conf"] = self.clash["key_conf"] = None
        info = ordering.transition_info(self.a, self.clash, S)
        self.assertTrue(info["bad"])
        self.assertNotIn("key unsure, check by ear", info["notes"])


class SavingTags(unittest.TestCase):
    def _run(self, **track_fields):
        t = mk("Song", "8A", 120, 0.5, "/tmp/song.mp3")
        t.update(track_fields)
        saved = (server.S.seq, server.S.aside)
        server.S.seq, server.S.aside = [t, mk("Other", "9A", 121, 0.6)], []
        self.addCleanup(lambda: setattr(server.S, "seq", saved[0]) or setattr(server.S, "aside", saved[1]))
        with patch.object(analysis, "write_tags") as wt:
            try:
                server._edit({"cmd": "write_tags", "args": [1]})
                return t, wt, None
            except ValueError as e:
                return t, wt, str(e)

    def test_a_confident_estimated_key_can_be_saved(self):
        t, wt, err = self._run(key_src="detected", key_conf=0.9)
        self.assertIsNone(err)
        wt.assert_called_once_with("/tmp/song.mp3", key="8A", bpm=None)
        self.assertEqual(t["key_src"], "saved")

    def test_a_doubtful_key_is_never_written_into_a_file(self):
        t, wt, err = self._run(key_src="detected", key_conf=0.6)
        self.assertIn("too uncertain", err)
        wt.assert_not_called()
        self.assertEqual(t["key_src"], "detected")

    def test_a_doubtful_key_is_skipped_but_the_bpm_still_saves(self):
        t, wt, err = self._run(key_src="detected", key_conf=0.6, bpm_src="detected")
        self.assertIsNone(err)
        wt.assert_called_once_with("/tmp/song.mp3", key=None, bpm=120)
        self.assertEqual((t["key_src"], t["bpm_src"]), ("detected", "saved"))


class KeycheckTool(unittest.TestCase):
    def test_marks(self):
        self.assertEqual(keycheck.mark("8A", "8A"), "=")
        self.assertEqual(keycheck.mark("8A", "9A"), "~")
        self.assertEqual(keycheck.mark("8A", "3B"), "X")
        self.assertEqual(keycheck.mark(None, "8A"), "")

    def test_mixxx_key_numbers(self):
        self.assertEqual(keycheck.mixxx_id_to_camelot(1), "8B")    # C major
        self.assertEqual(keycheck.mixxx_id_to_camelot(12), "1B")   # B major
        self.assertEqual(keycheck.mixxx_id_to_camelot(13), "5A")   # C minor
        self.assertEqual(keycheck.mixxx_id_to_camelot(22), "8A")   # A minor
        self.assertIsNone(keycheck.mixxx_id_to_camelot(0))
        self.assertIsNone(keycheck.mixxx_id_to_camelot(None))

    def test_truth_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "truth.csv"
            p.write_text("# my keys\nMy Track.mp3,8A\nother song,Fm\nbad line\nx,not a key\n")
            truth = keycheck.load_truth(p)
        self.assertEqual(truth, {"my track.mp3": "8A", "other song": "4A"})
        self.assertEqual(keycheck.lookup_truth(truth, "/m/My Track.mp3", None), "8A")
        self.assertEqual(keycheck.lookup_truth(truth, "/m/x.mp3", "Other Song"), "4A")
        self.assertIsNone(keycheck.lookup_truth(truth, "/m/none.mp3", None))

    def test_mixxx_library_is_read_from_a_copy(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "mixxxdb.sqlite"
            song = Path(d) / "song.mp3"
            song.write_bytes(b"0")
            con = sqlite3.connect(db)
            con.execute("create table track_locations (id integer primary key, location text)")
            con.execute("create table library (id integer primary key, location integer, key text, key_id integer)")
            con.execute("insert into track_locations values (1, ?)", (str(song),))
            con.execute("insert into track_locations values (2, '/gone/b.mp3')")
            con.execute("insert into library values (1, 1, 'Bb', 11)")   # written as text
            con.execute("insert into library values (2, 2, '', 22)")     # only the key number
            con.commit(); con.close()
            before = db.read_bytes()
            got = keycheck.load_mixxx(db)
            self.assertEqual(db.read_bytes(), before)
        self.assertEqual(got[str(song.resolve())], "6B")
        self.assertEqual(got[str(Path("/gone/b.mp3").resolve())], "8A")

    def test_summary_counts(self):
        rows = [{"mixxx": "8A", "old": "8A", "new": "8A"}, {"mixxx": "8A", "old": "3B", "new": "9A"},
                {"mixxx": "8A", "old": "3B", "new": "3B"}]
        text = "\n".join(keycheck.summarise(rows))
        self.assertIn("vs Mixxx (3 tracks)", text)
        old = [l for l in text.splitlines() if l.startswith("  old")][0].split()
        new = [l for l in text.splitlines() if l.startswith("  new")][0].split()
        self.assertEqual(old[1:], ["1", "0", "2"])
        self.assertEqual(new[1:], ["1", "1", "1"])


if __name__ == "__main__":
    unittest.main()
