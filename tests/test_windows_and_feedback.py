import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from jogwheel import platforms, signing, update_key, updater, version, windows_entry
from jogwheel.core import feedback


class _DummyJob:
    def __init__(self):
        self.steps = []

    def update(self, done, total, message):
        self.steps.append((done, total, message))


class FeedbackTests(unittest.TestCase):
    def test_validation_and_scrubbing(self):
        home = str(Path.home())
        scrubbed = feedback.scrub_text(f"Error reading {home}/Music/secret_set.mp3")
        self.assertNotIn(home, scrubbed)
        self.assertIn("~/Music/secret_set.mp3", scrubbed)

        with self.assertRaises(ValueError):
            feedback.submit_feedback("invalid", "Valid title", "Valid details text")
        with self.assertRaises(ValueError):
            feedback.submit_feedback("bug", "No", "Valid details text")
        with self.assertRaises(ValueError):
            feedback.submit_feedback("bug", "Valid title", "abc")

    def test_submit_to_local_relay(self):
        received = []

        class RelayHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8")
                received.append(json.loads(body))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), RelayHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}/report"
            with mock.patch.dict(os.environ, {"JOGWHEEL_FEEDBACK_URL": url}):
                res = feedback.submit_feedback(
                    "suggestion",
                    "Add BPM lock toggle",
                    "Would love a quick toggle to keep BPM locked when sorting.",
                    contact="dj@example.com",
                    include_diagnostics=True,
                )
            self.assertTrue(res["sent"])
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["category"], "suggestion")
            self.assertEqual(received[0]["title"], "Add BPM lock toggle")
            self.assertIn("JogWheel:", received[0]["diagnostics"])
        finally:
            srv.shutdown()
            srv.server_close()


class WindowsPackagingAndUpdaterTests(unittest.TestCase):
    def test_bundled_ffmpeg_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            fake_ff = bin_dir / "ffmpeg.exe"
            fake_ff.write_bytes(b"MZ")
            with mock.patch.object(platforms, "OS", "windows"), \
                 mock.patch.object(platforms, "is_frozen", return_value=True), \
                 mock.patch.object(platforms, "bundle_dir", return_value=root):
                self.assertEqual(platforms.ffmpeg_path(), str(fake_ff))

    def test_windows_installer_check_and_stage(self):
        seed = bytes.fromhex("11" * 32)
        pub_hex = signing.public_key(seed).hex()
        fake_exe = b"MZ-FAKE-WINDOWS-INSTALLER-PAYLOAD"
        sig_hex = signing.sign(seed, fake_exe).hex()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            exe_file = tmp_path / "JogWheel-Setup-99.0.0.exe"
            sig_file = tmp_path / "JogWheel-Setup-99.0.0.exe.sig"
            exe_file.write_bytes(fake_exe)
            sig_file.write_text(sig_hex, encoding="utf-8")

            release_payload = {
                "tag_name": "v99.0.0",
                "html_url": "https://github.com/CypherRSA/JogWheel/releases/tag/v99.0.0",
                "body": "Windows and Linux release",
                "assets": [
                    {
                        "name": "JogWheel-Setup-99.0.0.exe",
                        "size": len(fake_exe),
                        "browser_download_url": exe_file.as_uri(),
                    },
                    {
                        "name": "JogWheel-Setup-99.0.0.exe.sig",
                        "size": len(sig_hex),
                        "browser_download_url": sig_file.as_uri(),
                    },
                ],
            }

            cfg_dir = tmp_path / "cfg"
            cache_dir = tmp_path / "cache"
            cfg_dir.mkdir()
            cache_dir.mkdir()

            with mock.patch.object(platforms, "OS", "windows"), \
                 mock.patch.object(platforms, "is_frozen", return_value=True), \
                 mock.patch.object(platforms, "config_dir", return_value=cfg_dir), \
                 mock.patch.object(platforms, "cache_dir", return_value=cache_dir), \
                 mock.patch.object(update_key, "PUBLIC_KEY_HEX", pub_hex), \
                 mock.patch.object(updater, "ALLOW_FILE_URLS", True), \
                 mock.patch.object(updater, "_fetch_json", return_value=release_payload):
                info = updater.check()
                self.assertTrue(info["newer"])
                self.assertTrue(info["signed"])
                self.assertTrue(info["can_install"])
                self.assertTrue(info["installer_mode"])

                job = _DummyJob()
                res = updater.download_and_apply(job, info, root=tmp_path)
                self.assertEqual(res["to"], "99.0.0")
                self.assertTrue(res["restart_supported"])
                staged = Path(res["installer"])
                self.assertTrue(staged.is_file())
                self.assertEqual(staged.read_bytes(), fake_exe)

                if os.name == "nt":
                    import ctypes
                    with mock.patch.object(ctypes.windll.shell32, "ShellExecuteW", return_value=42) as se_mock:
                        launched = updater.launch_pending_installer()
                        self.assertTrue(launched)
                        se_mock.assert_called_once()
                        self.assertEqual(se_mock.call_args[0][2], str(staged))
                        self.assertIn("/SILENT", se_mock.call_args[0][3])
                else:
                    with mock.patch.object(subprocess, "Popen") as popen_mock:
                        launched = updater.launch_pending_installer()
                        self.assertTrue(launched)
                        popen_mock.assert_called_once()
                        cmd = popen_mock.call_args[0][0]
                        self.assertEqual(cmd[0], str(staged))
                        self.assertEqual(cmd[1], "/SILENT")

    def test_single_instance_reuses_running_server(self):
        class StateHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"app":"JogWheel","version":"0.3.6"}')
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), StateHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            port = srv.server_address[1]
            with mock.patch.object(windows_entry.webbrowser, "open") as open_mock:
                rc = windows_entry.main(["--port", str(port)])
                self.assertEqual(rc, 0)
                open_mock.assert_called_once_with(f"http://127.0.0.1:{port}/")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_icon_generator(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_icon", Path(__file__).resolve().parent.parent / "packaging/windows/make_icon.py")
        make_icon = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(make_icon)
        with tempfile.TemporaryDirectory() as tmp:
            ico = Path(tmp) / "test.ico"
            make_icon.build_ico(ico)
            data = ico.read_bytes()
            self.assertGreater(len(data), 1000)
            self.assertEqual(data[:4], b"\x00\x00\x01\x00")
