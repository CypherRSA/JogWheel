import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jogwheel import config, server, updater, windows_entry


class UpdateChannelsTests(unittest.TestCase):
    def test_version_ordering_and_compat(self):
        self.assertEqual(updater.parse_version("v0.4.0-beta.2"), (0, 4, 0))
        self.assertTrue(updater.is_newer("0.4.0-beta.1", "0.3.10"))
        self.assertTrue(updater.is_newer("0.4.0-beta.2", "0.4.0-beta.1"))
        self.assertTrue(updater.is_newer("0.4.0", "0.4.0-beta.2"))
        self.assertFalse(updater.is_newer("0.4.0-beta.1", "0.4.0"))

    def test_config_defaults_and_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("jogwheel.platforms.config_dir", return_value=Path(tmp)):
                loaded = config.load()
                self.assertTrue(loaded["auto_check_updates"])
                self.assertEqual(loaded["update_channel"], "stable")

                saved = config.save({"auto_check_updates": False, "update_channel": "beta"})
                self.assertFalse(saved["auto_check_updates"])
                self.assertEqual(saved["update_channel"], "beta")

                bad = config.save({"update_channel": "nightly"})
                self.assertEqual(bad["update_channel"], "stable")

    def test_check_stable_vs_beta(self):
        stable_payload = {"tag_name": "v0.3.10", "prerelease": False, "assets": [], "body": "Stable notes"}
        beta_list = [
            {"tag_name": "v0.4.0-beta.2", "prerelease": True, "draft": False, "assets": [], "body": "Beta 2"},
            {"tag_name": "v0.5.0-beta.1", "prerelease": True, "draft": True, "assets": [], "body": "Draft"},
            {"tag_name": "v0.3.10", "prerelease": False, "draft": False, "assets": [], "body": "Stable"},
        ]
        with mock.patch.object(updater, "_fetch_json", return_value=stable_payload) as fetch_mock, \
             mock.patch.object(updater, "VERSION", "0.3.9"):
            res = updater.check(channel="stable")
            self.assertEqual(res["channel"], "stable")
            self.assertFalse(res["prerelease"])
            self.assertTrue(res["newer"])
            self.assertTrue(fetch_mock.call_args[0][0].endswith("/releases/latest"))

        with mock.patch.object(updater, "_fetch_json", return_value=beta_list) as fetch_mock, \
             mock.patch.object(updater, "VERSION", "0.3.9"):
            res = updater.check(channel="beta")
            self.assertEqual(res["channel"], "beta")
            self.assertTrue(res["prerelease"])
            self.assertTrue(res["newer"])
            self.assertIn("0.4.0-beta.2", res["message"])
            self.assertIn("/releases?per_page=15", fetch_mock.call_args[0][0])

    def test_windows_entry_launches_pending_installer_on_restart(self):
        with mock.patch.object(windows_entry, "_running_url", return_value=None), \
             mock.patch.object(server, "serve", return_value=server.RESTART_CODE), \
             mock.patch.object(updater, "launch_pending_installer", return_value=True) as launch_mock:
            rc = windows_entry.main(["--no-browser"])
            self.assertEqual(rc, 0)
            launch_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
