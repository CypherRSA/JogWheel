import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))

import launcher
from jogwheel import platforms


def fake_app(root, folder, version, healthy=True, exit_code=0):
    """A stand-in 'jogwheel' package: reports healthy (or crashes) when started."""
    d = Path(root) / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "__init__.py").write_text("")
    if healthy:
        body = ("import json, os, pathlib\n"
                "cfg = pathlib.Path(os.environ['JW_TEST_CFG'])\n"
                f"(cfg / 'healthy.json').write_text(json.dumps({{'version': '{version}', 'pid': os.getpid()}}))\n")
    else:
        body = f"raise SystemExit({exit_code})\n"
    (d / "__main__.py").write_text(body)
    (d / "marker.txt").write_text(version)


class LauncherCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.root, self.cfg = t / "app", t / "cfg"
        self.root.mkdir(); self.cfg.mkdir()
        self.env = mock.patch.dict(os.environ, {"JW_TEST_CFG": str(self.cfg), "XDG_CONFIG_HOME": str(t),
                                                 "APPDATA": str(t)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def pending(self, to):
        (self.cfg / "update_pending.json").write_text(json.dumps({"from": "1.0.0", "to": to}))


class Pieces(LauncherCase):
    def test_config_dir_matches_the_app(self):
        self.assertEqual(launcher.config_dir(), platforms.config_dir())

    def test_recovers_from_crash_between_the_two_renames(self):
        fake_app(self.root, "jogwheel.previous", "1.0.0")
        self.assertTrue(launcher.recover_if_broken(self.root))
        self.assertEqual((self.root / "jogwheel" / "marker.txt").read_text(), "1.0.0")
        self.assertFalse(launcher.recover_if_broken(self.root))

    def test_restore_previous_puts_everything_back(self):
        fake_app(self.root, "jogwheel", "2.0.0", healthy=False)
        fake_app(self.root, "jogwheel.previous", "1.0.0")
        (self.root / "jogwheel.previous" / "_requirements.txt").write_text("old\n")
        (self.root / "requirements.txt").write_text("new\n")
        self.assertTrue(launcher.restore_previous(self.root, self.cfg, {"to": "2.0.0"}, "crashed"))
        self.assertEqual((self.root / "jogwheel" / "marker.txt").read_text(), "1.0.0")
        self.assertEqual((self.root / "requirements.txt").read_text(), "old\n")
        self.assertFalse((self.root / "jogwheel" / "_requirements.txt").exists())
        self.assertFalse((self.root / "jogwheel.failed").exists())
        failed = json.loads((self.cfg / "failed_update.json").read_text())
        self.assertEqual((failed["version"], failed["reason"]), ("2.0.0", "crashed"))

    def test_nothing_to_restore(self):
        self.assertFalse(launcher.restore_previous(self.root, self.cfg, {"to": "2"}, "x"))

    def test_wait_healthy(self):
        class P:
            pid = 42
            def __init__(self, dead=False): self.dead = dead
            def poll(self): return 1 if self.dead else None
        hf = self.cfg / "healthy.json"
        hf.write_text(json.dumps({"version": "2.0.0", "pid": 42}))
        self.assertTrue(launcher.wait_healthy(P(), "2.0.0", hf, 1, sleep=lambda s: None))
        self.assertFalse(launcher.wait_healthy(P(), "3.0.0", hf, 0.3, sleep=lambda s: None))  # wrong version
        hf.write_text(json.dumps({"version": "2.0.0", "pid": 7}))
        self.assertFalse(launcher.wait_healthy(P(dead=True), "2.0.0", hf, 1, sleep=lambda s: None))  # wrong process


class EndToEnd(LauncherCase):
    def test_good_update_is_confirmed(self):
        fake_app(self.root, "jogwheel", "2.0.0")
        fake_app(self.root, "jogwheel.previous", "1.0.0")
        self.pending("2.0.0")
        self.assertEqual(launcher.run_once([], self.root, self.cfg, timeout=20), 0)
        self.assertFalse((self.cfg / "update_pending.json").exists())
        self.assertEqual((self.root / "jogwheel" / "marker.txt").read_text(), "2.0.0")
        self.assertTrue((self.root / "jogwheel.previous").exists())  # kept as a safety net

    def test_crashing_update_is_rolled_back_automatically(self):
        fake_app(self.root, "jogwheel", "2.0.0", healthy=False, exit_code=3)
        fake_app(self.root, "jogwheel.previous", "1.0.0")
        self.pending("2.0.0")
        self.assertEqual(launcher.run_once([], self.root, self.cfg, timeout=20), launcher.ROLLED_BACK)
        self.assertEqual((self.root / "jogwheel" / "marker.txt").read_text(), "1.0.0")
        failed = json.loads((self.cfg / "failed_update.json").read_text())
        self.assertEqual(failed["version"], "2.0.0")
        self.assertIn("exit code 3", failed["reason"])
        self.assertFalse((self.cfg / "update_pending.json").exists())
        # the next start runs the old version normally
        (self.root / "jogwheel" / "__main__.py").write_text("raise SystemExit(0)\n")
        self.assertEqual(launcher.run_once([], self.root, self.cfg, timeout=20), 0)

    def test_normal_start_without_update_just_runs(self):
        fake_app(self.root, "jogwheel", "1.0.0", healthy=False, exit_code=7)
        self.assertEqual(launcher.run_once([], self.root, self.cfg, timeout=20), 7)
        self.assertFalse((self.cfg / "failed_update.json").exists())

    def test_restart_code_is_passed_through(self):
        fake_app(self.root, "jogwheel", "1.0.0", healthy=False, exit_code=launcher.RESTART_CODE)
        self.assertEqual(launcher.run_once([], self.root, self.cfg, timeout=20), launcher.RESTART_CODE)


if __name__ == "__main__":
    unittest.main()
