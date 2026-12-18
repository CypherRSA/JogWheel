import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import mk
from jogwheel.core import analysis, drops, library, ordering


def _make_minimal_aiff(path: Path) -> None:
    """Create a valid minimal 1-second silent 16-bit mono 44.1kHz AIFF file."""
    num_frames = 44100
    pcm = b"\x00\x00" * num_frames
    comm_data = struct.pack(">hIh10s", 1, num_frames, 16, b"\x40\x0e\xac\x44\x00\x00\x00\x00\x00\x00")
    comm_chunk = b"COMM" + struct.pack(">I", len(comm_data)) + comm_data
    ssnd_data = struct.pack(">II", 0, 0) + pcm
    ssnd_chunk = b"SSND" + struct.pack(">I", len(ssnd_data)) + ssnd_data
    body = b"AIFF" + comm_chunk + ssnd_chunk
    path.write_bytes(b"FORM" + struct.pack(">I", len(body)) + body)


class _DummyJob:
    def __init__(self):
        self.updates = []

    def update(self, cur, total, msg=""):
        self.updates.append((cur, total, msg))


class SetSorterProTests(unittest.TestCase):
    def test_pinned_slots_stay_fixed_and_optimize_neighbors(self):
        # Track 0 (8A, 124) is pinned at slot 1.
        # Track 1 (8A, 124) mixes cleanly with Track 0; Track 2 (2B, 148) clashes badly.
        tracks = [
            mk("Anchor", "8A", 124, 0.5),
            mk("Clash", "2B", 148, 0.5),
            mk("SmoothA", "8A", 124, 0.5),
            mk("SmoothB", "9A", 125, 0.5),
        ]
        # Place Anchor at index 1 initially: [Clash, Anchor, SmoothA, SmoothB]
        seq = [tracks[1], tracks[0], tracks[2], tracks[3]]
        res = ordering.reorder(seq, "up", ordering.Settings(), pinned={1})
        self.assertEqual(res[1]["name"], "Anchor")
        # Neighbor before Anchor (slot 0) should be one of the smooth tracks, not Clash
        self.assertNotEqual(res[0]["name"], "Clash")

    def test_aiff_write_tags_preserves_aiff_container_and_supports_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            aiff_file = Path(tmp) / "sample.aif"
            backup_file = Path(tmp) / "tag_backups.json"
            _make_minimal_aiff(aiff_file)
            self.assertEqual(aiff_file.read_bytes()[:4], b"FORM")
            self.assertEqual(aiff_file.read_bytes()[8:12], b"AIFF")

            with patch.object(analysis, "TAG_BACKUP_FILE", backup_file):
                analysis.write_tags(aiff_file, key="8A", bpm=122)
                # Container header must remain valid IFF/AIFF
                hdr = aiff_file.read_bytes()[:12]
                self.assertEqual(hdr[:4], b"FORM")
                self.assertEqual(hdr[8:12], b"AIFF")
                tags = analysis.read_tags(aiff_file)
                self.assertEqual(tags["key"], "8A")
                self.assertEqual(round(tags["bpm"]), 122)

                analysis.undo_tags(aiff_file)
                reverted = analysis.read_tags(aiff_file)
                self.assertFalse(reverted.get("key"))
                self.assertFalse(reverted.get("bpm"))

    def test_drops_download_records_exact_file_and_uses_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "Drops"
            fake_catalog = {
                "id": "jaivarena",
                "name": "Jaiv'Arena",
                "tracks": [
                    {"id": "vid000001", "title": "First Track"},
                    {"id": "vid000002", "title": "Second Track"},
                ],
            }

            class FakeYDL:
                def __init__(self, opts):
                    self.tpl = opts["outtmpl"]

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def extract_info(self, url, download=False):
                    vid = url.split("=")[-1]
                    p = Path(self.tpl.replace("%(id)s", vid).replace("%(ext)s", "webm"))
                    p.write_bytes(b"fake-audio")
                    return {"id": vid, "ext": "webm"}

                def prepare_filename(self, info):
                    return self.tpl.replace("%(id)s", info["id"]).replace("%(ext)s", info["ext"])

            class FakeMod:
                YoutubeDL = FakeYDL

            def fake_conv(raw_file, mp3_file, title, artist, quality="0"):
                mp3_file.write_bytes(b"ID3-fake-mp3-" + title.encode())

            with (
                patch.object(drops, "fetch_catalog", return_value=fake_catalog),
                patch.object(drops, "_import_ytdlp", return_value=FakeMod),
                patch.object(drops, "_convert_to_mp3", side_effect=fake_conv),
                patch("shutil.which", return_value="/usr/bin/ffmpeg"),
                patch("jogwheel.config.load", return_value={"mp3_quality": "0"}),
            ):
                r1 = drops.download_track(_DummyJob(), "jaivarena", "vid000001", str(out_dir))
                r2 = drops.download_track(_DummyJob(), "jaivarena", "vid000002", str(out_dir))
                self.assertEqual(r1["title"], "First Track")
                self.assertEqual(r2["title"], "Second Track")
                manifest = drops._manifest_path(out_dir)
                import json
                saved = json.loads(manifest.read_text(encoding="utf-8"))
                self.assertEqual(saved["vid000001"], "First Track.mp3")
                self.assertEqual(saved["vid000002"], "Second Track.mp3")


    def test_drops_parallel_downloads_and_403_handling(self):
        import concurrent.futures
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "Drops"
            fake_catalog = {
                "id": "jaivarena",
                "name": "Jaiv'Arena",
                "tracks": [
                    {"id": "vid000001", "title": "Parallel One"},
                    {"id": "vid000002", "title": "Parallel Two"},
                    {"id": "vid000003", "title": "Blocked Track"},
                ],
            }

            class FakeYDL:
                def __init__(self, opts):
                    self.tpl = opts["outtmpl"]

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def extract_info(self, url, download=False):
                    vid = url.split("=")[-1]
                    if vid == "vid000003":
                        raise RuntimeError("ERROR: unable to download video data: HTTP Error 403: Forbidden")
                    p = Path(self.tpl.replace("%(id)s", vid).replace("%(ext)s", "webm"))
                    p.write_bytes(b"fake-audio-" + vid.encode())
                    return {"id": vid, "ext": "webm"}

                def prepare_filename(self, info):
                    return self.tpl.replace("%(id)s", info["id"]).replace("%(ext)s", info["ext"])

            class FakeMod:
                YoutubeDL = FakeYDL

            def fake_conv(raw_file, mp3_file, title, artist, quality="0"):
                mp3_file.write_bytes(b"ID3-" + title.encode())

            with (
                patch.object(drops, "fetch_catalog", return_value=fake_catalog),
                patch.object(drops, "_import_ytdlp", return_value=FakeMod),
                patch.object(drops, "_convert_to_mp3", side_effect=fake_conv),
                patch("shutil.which", return_value="/usr/bin/ffmpeg"),
                patch("jogwheel.config.load", return_value={"mp3_quality": "0"}),
            ):
                ch_dir = out_dir / "Jaiv'Arena"
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
                    f1 = ex.submit(drops.download_track, _DummyJob(), "jaivarena", "vid000001", str(ch_dir))
                    f2 = ex.submit(drops.download_track, _DummyJob(), "jaivarena", "vid000002", str(ch_dir))
                    r1, r2 = f1.result(), f2.result()
                self.assertEqual({r1["title"], r2["title"]}, {"Parallel One", "Parallel Two"})
                self.assertEqual(set(drops.list_downloaded("jaivarena", str(out_dir))), {"vid000001", "vid000002"})
                with self.assertRaises(ValueError) as ctx:
                    drops.download_track(_DummyJob(), "jaivarena", "vid000003", str(out_dir))
                self.assertIn("403", str(ctx.exception))

    def test_library_save_list_get_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            sets_file = Path(tmp) / "sets.json"
            with patch.object(library, "SETS_FILE", sets_file):
                t1 = mk("Track A", "8A", 122, 0.4, "/tmp/a.mp3")
                t2 = mk("Track B", "9A", 124, 0.6, "/tmp/b.mp3")
                t3 = mk("Track C", "4B", 140, 0.9, "/tmp/c.mp3")
                saved = library.save_set(
                    "Friday Warmup",
                    "up",
                    "/tmp",
                    [t1, t2],
                    [(t3, "Key clash")],
                    pinned_paths=["/tmp/b.mp3"],
                )
                self.assertEqual(saved["name"], "Friday Warmup")
                items = library.list_sets()
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["count"], 2)
                self.assertEqual(items[0]["aside_count"], 1)
                fetched = library.get_set(saved["id"])
                self.assertEqual([t["path"] for t in fetched["tracks"]], ["/tmp/a.mp3", "/tmp/b.mp3"])
                self.assertTrue(fetched["tracks"][1]["pinned"])
                library.delete_set(saved["id"])
                self.assertEqual(library.list_sets(), [])


if __name__ == "__main__":
    unittest.main()
