import json, os, sys, tempfile, time, unittest, urllib.error, zipfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent))

from jogwheel import signing, update_key, updater

CURRENT, NEW = "1.0.0", "1.1.0"


class Job:
    def __init__(self):
        self.calls = []

    def update(self, *a):
        self.calls.append(a)


def build_zip(path, version, files=None, top="jogwheel-%s", extra=None):
    """A minimal fake release. `files` overrides the package files; `extra` adds raw entries."""
    pkg = {"__init__.py": "", "version.py": f'VERSION = "{version}"\n', "server.py": ""}
    pkg.update(files or {})
    with zipfile.ZipFile(path, "w") as z:
        base = top % version if "%s" in top else top
        for name, body in pkg.items():
            z.writestr(f"{base}/jogwheel/{name}", body)
        z.writestr(f"{base}/requirements.txt", "mutagen\nnewlib\n")
        for info, body in (extra or []):
            z.writestr(info, body)


class UpdaterCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(t / "cfg"), "APPDATA": str(t / "cfg"),
                                                 "LOCALAPPDATA": str(t / "cache")})
        self.env.start()
        self.seed, self.pub = signing.generate_keypair()
        self.patches = [mock.patch.object(update_key, "PUBLIC_KEY_HEX", self.pub.hex()),
                        mock.patch.object(updater, "ALLOW_FILE_URLS", True),
                        mock.patch.object(updater, "VERSION", CURRENT)]
        for p in self.patches:
            p.start()
        self.root = t / "app"
        (self.root / "jogwheel").mkdir(parents=True)
        (self.root / "jogwheel" / "__init__.py").write_text("")
        (self.root / "jogwheel" / "version.py").write_text(f'VERSION = "{CURRENT}"\n')
        (self.root / "requirements.txt").write_text("mutagen\n")
        self.t = t

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.env.stop()
        self.tmp.cleanup()

    def release(self, version=NEW, tag=None, sign_with=None, tamper=False, **zip_kw):
        z = self.t / f"r-{version}.zip"
        build_zip(z, version, **zip_kw)
        data = z.read_bytes()
        sig = signing.sign(sign_with or self.seed, data)
        if tamper:
            z.write_bytes(data + b"extra")
        s = self.t / f"r-{version}.sig"
        s.write_text(sig.hex() + "\n")
        return {"zip": z.as_uri(), "sig": s.as_uri(), "latest": tag or f"v{version}", "size": len(data)}

    def installed_version(self):
        return (self.root / "jogwheel" / "version.py").read_text()

    def assertUntouched(self):
        self.assertIn(CURRENT, self.installed_version())
        self.assertFalse((self.root / "jogwheel.previous").exists())
        self.assertFalse((updater._state("update_pending.json")).exists())
        self.assertFalse((self.root / "jogwheel.new").exists())

    def apply(self, info, root=None):
        return updater.download_and_apply(Job(), info, root or self.root)


class Basics(unittest.TestCase):
    def test_versions(self):
        self.assertTrue(updater.is_newer("v0.2.0", "0.1.9"))
        self.assertTrue(updater.is_newer("1.0", "0.9.9"))
        self.assertFalse(updater.is_newer("v0.1.0", "0.1.0"))
        self.assertFalse(updater.is_newer("0.0.9", "0.1.0"))

    def test_configured(self):
        self.assertFalse(updater.configured("OWNER/jogwheel"))
        self.assertTrue(updater.configured("CypherRSA/JogWheel"))

    def test_signing_ready(self):
        with mock.patch.object(update_key, "PUBLIC_KEY_HEX", ""):
            self.assertFalse(updater.signing_ready())
        with mock.patch.object(update_key, "PUBLIC_KEY_HEX", "ab" * 32):
            self.assertTrue(updater.signing_ready())
        with mock.patch.object(update_key, "PUBLIC_KEY_HEX", "zz" * 32):
            self.assertFalse(updater.signing_ready())


class Install(UpdaterCase):
    def test_good_update_installs_and_keeps_previous(self):
        r = self.apply(self.release())
        self.assertIn(NEW, self.installed_version())
        self.assertIn(CURRENT, (self.root / "jogwheel.previous" / "version.py").read_text())
        pending = json.loads(updater._state("update_pending.json").read_text())
        self.assertEqual((pending["from"], pending["to"]), (CURRENT, NEW))
        self.assertTrue(r["deps_changed"])
        self.assertEqual((self.root / "jogwheel.previous" / "_requirements.txt").read_text(), "mutagen\n")
        self.assertIn("newlib", (self.root / "requirements.txt").read_text())
        self.assertFalse(updater._state("update.lock").exists())

    def test_forged_signature_rejected(self):
        other_seed, _ = signing.generate_keypair()
        with self.assertRaisesRegex(updater.UpdateError, "signature"):
            self.apply(self.release(sign_with=other_seed))
        self.assertUntouched()

    def test_tampered_download_rejected(self):
        with self.assertRaisesRegex(updater.UpdateError, "signature"):
            self.apply(self.release(tamper=True))
        self.assertUntouched()

    def test_unsigned_release_and_missing_key_rejected(self):
        info = self.release(); info["sig"] = None
        with self.assertRaisesRegex(updater.UpdateError, "no signature"):
            self.apply(info)
        with mock.patch.object(update_key, "PUBLIC_KEY_HEX", ""):
            with self.assertRaisesRegex(updater.UpdateError, "no signing key"):
                self.apply(self.release())
        self.assertUntouched()

    def test_insecure_url_rejected(self):
        info = self.release(); info["zip"] = "http://example.com/x.zip"
        with self.assertRaisesRegex(updater.UpdateError, "secure"):
            self.apply(info)
        self.assertUntouched()

    def test_path_escape_rejected(self):
        info = self.release(extra=[("../evil.txt", "x")])
        with self.assertRaisesRegex(updater.UpdateError, "unsafe"):
            self.apply(info)
        self.assertFalse((self.t / "evil.txt").exists())
        self.assertUntouched()

    def test_symlink_rejected(self):
        link = zipfile.ZipInfo("jogwheel-1.1.0/jogwheel/link")
        link.external_attr = (0o120777) << 16
        with self.assertRaisesRegex(updater.UpdateError, "links"):
            self.apply(self.release(extra=[(link, "/etc/passwd")]))
        self.assertUntouched()

    def test_zip_bomb_limits(self):
        with mock.patch.object(updater, "MAX_FILES", 3):
            with self.assertRaisesRegex(updater.UpdateError, "too many"):
                self.apply(self.release())
        with mock.patch.object(updater, "MAX_UNPACKED", 10):
            with self.assertRaisesRegex(updater.UpdateError, "unexpected size"):
                self.apply(self.release())
        self.assertUntouched()

    def test_version_label_must_match_contents(self):
        with self.assertRaisesRegex(updater.UpdateError, "not 1.1.0"):
            self.apply(self.release(version="1.5.0", tag="v1.1.0"))
        self.assertUntouched()

    def test_replay_of_older_release_rejected(self):
        with self.assertRaisesRegex(updater.UpdateError, "isn't newer"):
            self.apply(self.release(version="0.9.0"))
        self.assertUntouched()

    def test_broken_new_code_rejected_before_install(self):
        with self.assertRaisesRegex(updater.UpdateError, "start-up check"):
            self.apply(self.release(files={"server.py": "def broken(:\n"}))
        with self.assertRaisesRegex(updater.UpdateError, "start-up check"):
            self.apply(self.release(files={"server.py": "import module_that_does_not_exist\n"}))
        self.assertUntouched()

    def test_not_jogwheel_rejected(self):
        z = self.t / "x.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("hello/readme.txt", "hi")
        s = self.t / "x.sig"; s.write_text(signing.sign(self.seed, z.read_bytes()).hex())
        with self.assertRaisesRegex(updater.UpdateError, "doesn't look like JogWheel"):
            self.apply({"zip": z.as_uri(), "sig": s.as_uri(), "latest": "v1.1.0"})
        self.assertUntouched()

    def test_git_checkout_is_never_overwritten(self):
        (self.root / ".git").mkdir()
        with self.assertRaisesRegex(updater.UpdateError, "git pull"):
            self.apply(self.release())
        self.assertIn(CURRENT, self.installed_version())

    def test_lock_blocks_second_update_but_stale_lock_is_ignored(self):
        lock = updater._state("update.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("x")
        with self.assertRaisesRegex(updater.UpdateError, "already in progress"):
            self.apply(self.release())
        old = time.time() - 4000
        os.utime(lock, (old, old))
        self.apply(self.release())
        self.assertIn(NEW, self.installed_version())

    def test_failed_swap_leaves_current_version_working(self):
        with mock.patch.object(updater.os, "rename", side_effect=OSError("busy")):
            with self.assertRaisesRegex(updater.UpdateError, "Nothing was changed"):
                self.apply(self.release())
        self.assertUntouched()


class Check(UpdaterCase):
    def release_json(self, tag="v1.1.0", assets=("zip", "sig")):
        ver = tag.lstrip("v")
        names = {"zip": f"jogwheel-{ver}.zip", "sig": f"jogwheel-{ver}.zip.sig"}
        return {"tag_name": tag, "body": "notes", "html_url": "https://github.com/x/y",
                "assets": [{"name": names[a], "size": 1234,
                            "browser_download_url": f"https://github.com/x/y/releases/download/{tag}/{names[a]}"}
                           for a in assets]}

    def check(self, data):
        with mock.patch.object(updater, "_fetch_json", return_value=data), \
             mock.patch.object(updater, "app_root", return_value=self.root):
            return updater.check()

    def test_signed_newer_release_can_install(self):
        i = self.check(self.release_json())
        self.assertTrue(i["newer"] and i["signed"] and i["can_install"])
        self.assertEqual(i["size"], 1234)

    def test_why_install_is_blocked(self):
        self.assertEqual(self.check(self.release_json(assets=("zip",)))["blocked"], "unsigned")
        with mock.patch.object(update_key, "PUBLIC_KEY_HEX", ""):
            self.assertEqual(self.check(self.release_json())["blocked"], "no_key")
        (self.root / ".git").mkdir()
        self.assertEqual(self.check(self.release_json())["blocked"], "git")

    def test_up_to_date_and_earlier_failure(self):
        self.assertFalse(self.check(self.release_json(tag="v1.0.0"))["newer"])
        updater._state("failed_update.json").parent.mkdir(parents=True, exist_ok=True)
        updater._state("failed_update.json").write_text(json.dumps({"version": "1.1.0", "reason": "crash"}))
        i = self.check(self.release_json())
        self.assertEqual(i["blocked"], "failed_before")
        self.assertFalse(i["can_install"])

    def test_friendly_network_errors(self):
        def raises(err):
            with mock.patch.object(updater, "_get", side_effect=err):
                with self.assertRaises(updater.UpdateError) as c:
                    updater._fetch_json("https://api.github.com/x")
                return str(c.exception)
        http = lambda code: urllib.error.HTTPError("u", code, "m", {}, None)
        self.assertIn("No release", raises(http(404)))
        self.assertIn("limiting", raises(http(403)))
        self.assertIn("internet", raises(urllib.error.URLError("down")))


if __name__ == "__main__":
    unittest.main()
