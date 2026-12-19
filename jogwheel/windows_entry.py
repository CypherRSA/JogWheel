"""Windows desktop entry point for packaged JogWheel builds.

- Prevents duplicate instances: if JogWheel is already listening on 127.0.0.1:8765,
  opens the browser tab to the running instance and exits.
- Runs the local server loop and restarts cleanly when requested by the in-app updater.
"""
import argparse
import sys
import urllib.error
import urllib.request
import webbrowser

from jogwheel import server, updater, version


def _running_url(start_port=8765):
    import json
    for p in range(start_port, start_port + 20):
        url = f"http://127.0.0.1:{p}/"
        try:
            with urllib.request.urlopen(url + "api/health", timeout=0.35) as r:
                if r.status == 200:
                    data = json.loads(r.read().decode("utf-8", errors="ignore"))
                    if isinstance(data, dict) and data.get("app") == "JogWheel":
                        return url
        except (urllib.error.URLError, OSError, TimeoutError, ValueError):
            continue
    return None



def _hide_child_consoles():
    """Prevent windowed PyInstaller builds on Windows from flashing blank ffmpeg consoles."""
    import os
    import subprocess
    if os.name != "nt":
        return
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    detached = getattr(subprocess, "DETACHED_PROCESS", 0)
    new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    orig_popen = subprocess.Popen

    class _NoWindowPopen(orig_popen):
        def __init__(self, *args, **kwargs):
            flags = kwargs.get("creationflags", 0)
            if not (flags & (detached | new_console)):
                kwargs["creationflags"] = flags | no_window
            super().__init__(*args, **kwargs)

    subprocess.Popen = _NoWindowPopen


def main(argv=None):
    _hide_child_consoles()
    ap = argparse.ArgumentParser(prog="JogWheel", description="JogWheel for DJs")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    ap.add_argument("--version", action="version", version=f"JogWheel {version.VERSION}")
    args = ap.parse_args(argv)

    existing = _running_url(args.port)
    if existing:
        if not args.no_browser:
            webbrowser.open(existing)
        return 0

    first = True
    while True:
        code = server.serve(args.port, open_browser=(first and not args.no_browser))
        first = False
        if code == server.RESTART_CODE:
            if updater.launch_pending_installer():
                return 0
            continue
        return code


if __name__ == "__main__":
    sys.exit(main())
