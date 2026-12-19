import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jogwheel import server
from jogwheel.core import ordering


class FilePickerTests(unittest.TestCase):
    def test_list_dir_includes_audio_files_and_ignores_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            (root / "b_track.mp3").write_bytes(b"1234")
            (root / "a_track.wav").write_bytes(b"123456")
            (root / ".hidden.mp3").write_bytes(b"12")
            (root / "notes.txt").write_text("hi", encoding="utf-8")

            res = server._list_dir(str(root))
            self.assertEqual(res["audio"], 2)
            self.assertEqual([d["name"] for d in res["dirs"]], ["sub"])
            self.assertEqual([f["name"] for f in res["files"]], ["a_track.wav", "b_track.mp3"])
            self.assertEqual(res["files"][0]["size"], 6)
            self.assertEqual(res["files"][1]["size"], 4)

    def test_tempo_note_pluralizes_single_track(self):
        tracks = [{"bpm": 75.0}, {"bpm": 113.0}, {"bpm": 114.0}]
        note = ordering.tempo_note(tracks, ordering.Settings())
        self.assertIn("(1 track)", note)
        self.assertIn("(2 tracks)", note)

    def test_analyse_job_deduplicates_mixed_folder_and_file_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f1 = root / "one.mp3"
            f2 = root / "two.mp3"
            f1.write_bytes(b"a")
            f2.write_bytes(b"b")

            seen = []

            class DummyJob:
                def __init__(self):
                    self.detail = {}
                def check(self):
                    pass
                def update(self, *a, **kw):
                    pass

            def fake_build(path, cache, tags=None):
                seen.append(str(Path(path).resolve()))
                return {"path": str(path), "name": Path(path).name, "bpm": 120.0, "key": "8A", "energy": 0.5}

            with mock.patch.object(server.analysis, "load_cache", return_value={}),                  mock.patch.object(server.analysis, "save_cache"),                  mock.patch.object(server.analysis, "read_tags", return_value={}),                  mock.patch.object(server.analysis, "needs_audio", return_value=False),                  mock.patch.object(server.analysis, "build_track", side_effect=fake_build),                  mock.patch.object(server.ordering, "auto_settings", return_value=(ordering.Settings(), "")),                  mock.patch.object(server.ordering, "auto_build", side_effect=lambda tr, arc, st, **kw: (tr, [])), \
                 mock.patch.object(server.S, "view", return_value={}):
                server._analyse_job(DummyJob(), [str(root), str(f1)])

            self.assertEqual(seen, [str(f1.resolve()), str(f2.resolve())])


if __name__ == "__main__":
    unittest.main()
