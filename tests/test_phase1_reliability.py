import json
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from jogwheel import config, platforms, windows_entry
from jogwheel.core import analysis, drops, library


class Phase1ReliabilityTests(unittest.TestCase):
    def test_atomic_write_text_replaces_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "settings.json"
            platforms.atomic_write_text(target, '{"ok": 1}')
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"ok": 1})
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

            with mock.patch("os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    platforms.atomic_write_text(target, '{"ok": 2}')
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"ok": 1})
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_corrupted_json_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_file = root / "settings.json"
            cfg_file.write_text("{corrupt json", encoding="utf-8")
            with mock.patch.object(config, "path", return_value=cfg_file):
                loaded = config.load()
                self.assertIsInstance(loaded, dict)

            sets_file = root / "sets.json"
            sets_file.write_text("[not valid", encoding="utf-8")
            with mock.patch.object(library, "SETS_FILE", sets_file):
                self.assertEqual(library.list_sets(), [])

            manifest = root / ".jogwheel_manifest.json"
            manifest.write_text("{broken", encoding="utf-8")
            with mock.patch.object(drops, "_manifest_path", return_value=manifest),                  mock.patch.object(drops, "get_channel", return_value={"id": "c1", "name": "Test"}):
                self.assertEqual(drops.list_downloaded_map("c1", str(root)), {})

    def test_analysis_uses_platforms_ffmpeg_path(self):
        fake_bin = "/custom/bundle/bin/ffmpeg"
        fake_librosa = mock.MagicMock()
        fake_librosa.load.return_value = ([0.0, 0.0], 22050)
        with mock.patch.object(platforms, "ffmpeg_path", return_value=fake_bin), \
             mock.patch.object(subprocess, "run") as run_mock, \
             mock.patch.dict("sys.modules", {"librosa": fake_librosa}):
            y, sr = analysis._load_via_ffmpeg("song.mp3", 10, 90, 22050)
            self.assertEqual(sr, 22050)
            cmd = run_mock.call_args[0][0]
            self.assertEqual(cmd[0], fake_bin)

    def test_analysis_raises_when_ffmpeg_missing(self):
        with mock.patch.object(platforms, "ffmpeg_path", return_value=None):
            with self.assertRaises(FileNotFoundError):
                analysis._load_via_ffmpeg("song.mp3", 10, 90, 22050)

    def test_running_url_ignores_non_jogwheel_server(self):
        class OtherApp(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"app":"OtherApp"}')

            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), OtherApp)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            port = srv.server_address[1]
            self.assertIsNone(windows_entry._running_url(port))
        finally:
            srv.shutdown()
            srv.server_close()
