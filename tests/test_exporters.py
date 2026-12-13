import csv, sys, tempfile, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import mk
from jogwheel import exporters


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.src, self.usb = root / "music", root / "usb"
        self.src.mkdir(); self.usb.mkdir()
        self.tracks = []
        for i, (n, k, b) in enumerate([("One", "8A", 120), ("Two: Remix?", "9A", 121)], 1):
            p = self.src / f"{n.replace(':', '').replace('?', '')}.mp3"
            p.write_bytes(b"x" * 1000)
            t = mk(n, k, b, i / 2, str(p)); t["energy"] = i / 2
            self.tracks.append(t)

    def tearDown(self):
        self.tmp.cleanup()

    def test_m3u8_copy_uses_relative_numbered_files(self):
        r = exporters.export_set(self.tracks, "Friday", self.usb, "m3u8", copy_files=True)
        folder = Path(r["folder"])
        lines = (folder / "playlist.m3u8").read_text().splitlines()
        paths = [l for l in lines if not l.startswith("#")]
        self.assertEqual(len(paths), 2)
        self.assertTrue(paths[0].startswith("01 - "))
        for p in paths:
            self.assertTrue((folder / p).exists())

    def test_same_size_stale_usb_file_is_replaced(self):
        folder = self.usb / "JogWheel" / "Stale"
        folder.mkdir(parents=True)
        stale_file = folder / "01 - One.mp3"
        stale_file.write_bytes(b"y" * 1000)

        exporters.export_set(self.tracks, "Stale", self.usb, "m3u8", copy_files=True)

        self.assertEqual(stale_file.read_bytes(), b"x" * 1000)

    def test_relative_paths_survive_aliased_destination(self):
        """A symlinked/aliased drive path must still give plain relative playlist entries."""
        link = Path(self.tmp.name) / "usb_link"
        try:
            link.symlink_to(self.usb)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")
        r = exporters.export_set(self.tracks, "Aliased", link, "m3u8", copy_files=True)
        paths = [l for l in (Path(r["folder"]) / "playlist.m3u8").read_text().splitlines() if not l.startswith("#")]
        self.assertTrue(all(p[:5] in ("01 - ", "02 - ") for p in paths), paths)

    def test_rekordbox_xml_valid(self):
        r = exporters.export_set(self.tracks, "Friday", self.usb, "rekordbox_xml", copy_files=True)
        root = ET.parse(Path(r["folder"]) / "rekordbox.xml").getroot()
        tracks = root.find("COLLECTION").findall("TRACK")
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0].get("Tonality"), "Am")
        self.assertTrue(tracks[0].get("Location").startswith("file://localhost/"))
        node = root.find("PLAYLISTS/NODE/NODE")
        self.assertEqual([t.get("Key") for t in node.findall("TRACK")], ["1", "2"])

    def test_csv(self):
        r = exporters.export_set(self.tracks, "Friday", self.usb, "csv", copy_files=False)
        with open(Path(r["folder"]) / "tracklist.csv", encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(len(rows), 3)

    def test_unavailable_format_and_bad_dest(self):
        with self.assertRaises(ValueError):
            exporters.export_set(self.tracks, "x", self.usb, "engine")
        with self.assertRaises(ValueError):
            exporters.export_set(self.tracks, "x", self.usb / "nope", "m3u8")

    def test_safe_name(self):
        self.assertEqual(exporters.safe_name('a/b:c*'), "a_b_c_")


if __name__ == "__main__":
    unittest.main()
