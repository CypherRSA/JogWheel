import sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jogwheel import updater


class Updater(unittest.TestCase):
    def test_versions(self):
        self.assertTrue(updater.is_newer("v0.2.0", "0.1.9"))
        self.assertTrue(updater.is_newer("1.0", "0.9.9"))
        self.assertFalse(updater.is_newer("v0.1.0", "0.1.0"))
        self.assertFalse(updater.is_newer("0.0.9", "0.1.0"))

    def test_configured(self):
        self.assertFalse(updater.configured("OWNER/jogwheel"))
        self.assertTrue(updater.configured("neptune/jogwheel"))

    def _zip(self, tmp, with_pkg=True, evil=False):
        z = Path(tmp) / "u.zip"
        with zipfile.ZipFile(z, "w") as f:
            if with_pkg:
                f.writestr("repo-abc/jogwheel/__init__.py", "NEW = True\n")
                f.writestr("repo-abc/requirements.txt", "mutagen\nnewlib\n")
            if evil:
                f.writestr("../evil.txt", "x")
        return z

    def test_apply_replaces_package_and_backs_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, backups = Path(tmp) / "app", Path(tmp) / "bk"
            (root / "jogwheel").mkdir(parents=True)
            (root / "jogwheel" / "__init__.py").write_text("OLD = True\n")
            (root / "requirements.txt").write_text("mutagen\n")
            info = updater.apply_zip(self._zip(tmp), root, backups)
            self.assertIn("NEW", (root / "jogwheel" / "__init__.py").read_text())
            self.assertTrue(info["deps_changed"])
            self.assertTrue(any(backups.rglob("__init__.py")))

    def test_rejects_non_jogwheel_and_unsafe_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "app"; root.mkdir()
            with self.assertRaises(ValueError):
                updater.apply_zip(self._zip(tmp, with_pkg=False), root, Path(tmp) / "bk")
            with self.assertRaises(ValueError):
                updater.apply_zip(self._zip(tmp, evil=True), root, Path(tmp) / "bk")


if __name__ == "__main__":
    unittest.main()
