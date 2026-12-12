import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jogwheel import platforms


class Platforms(unittest.TestCase):
    def test_basics(self):
        self.assertIn(platforms.OS, ("linux", "windows", "mac", "android"))
        self.assertTrue(platforms.config_dir().is_dir())
        self.assertIsInstance(platforms.removable_drives(), list)


if __name__ == "__main__":
    unittest.main()
