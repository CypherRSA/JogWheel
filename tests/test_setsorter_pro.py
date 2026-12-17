import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import mk
from jogwheel.core import library, ordering


class SetSorterProTests(unittest.TestCase):
    def test_pinned_slots_stay_fixed_during_reorder(self):
        tracks = [mk(f"Track {i}", "8A", 120 + i, 0.2 + 0.1 * i) for i in range(6)]
        pinned = {1, 4}
        res = ordering.reorder(tracks, "up", ordering.Settings(), pinned=pinned)
        self.assertEqual(res[1]["name"], "Track 1")
        self.assertEqual(res[4]["name"], "Track 4")
        self.assertEqual(len(res), 6)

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
