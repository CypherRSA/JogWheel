#!/usr/bin/env python3
"""Starts JogWheel, restarts it on request, and rolls back a bad update.

This file is deliberately tiny, uses only the standard library, and is never replaced by
the in-app updater, so it still works even if an update breaks the app.

After an update, the new version has a few seconds to report that it started properly.
If it crashes or stays silent, the previous version is put back automatically.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RESTART_CODE = 75
HEALTH_TIMEOUT = 45
ROLLED_BACK = "rolled_back"
ROOT = Path(__file__).resolve().parent


def config_dir():
    home = Path.home()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", home)) / "JogWheel"
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "JogWheel"
    else:
        env = os.environ.get("XDG_CONFIG_HOME")
        base = (Path(env) if env else home / ".config") / "jogwheel"
    base.mkdir(parents=True, exist_ok=True)
    return base


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def recover_if_broken(root):
    """A crash between the two renames of an update leaves no 'jogwheel' folder. Fix that."""
    pkg, prev = Path(root) / "jogwheel", Path(root) / "jogwheel.previous"
    if not (pkg / "__init__.py").is_file() and prev.is_dir():
        shutil.rmtree(pkg, ignore_errors=True)
        os.rename(prev, pkg)
        print("JogWheel: an update was interrupted, so the previous version was restored.")
        return True
    return False


def restore_previous(root, cfg, pending, reason):
    root, cfg = Path(root), Path(cfg)
    pkg, prev = root / "jogwheel", root / "jogwheel.previous"
    if not prev.is_dir():
        return False
    failed = root / "jogwheel.failed"
    shutil.rmtree(failed, ignore_errors=True)
    if pkg.exists():
        os.rename(pkg, failed)
    os.rename(prev, pkg)
    saved_req = pkg / "_requirements.txt"
    if saved_req.exists():
        shutil.copy2(saved_req, root / "requirements.txt")
        saved_req.unlink()
    (cfg / "failed_update.json").write_text(json.dumps(
        {"version": pending.get("to"), "reason": reason, "time": time.time()}))
    shutil.rmtree(failed, ignore_errors=True)
    return True


def wait_healthy(proc, expected_version, health_file, timeout, sleep=time.sleep):
    def ok():
        data = read_json(health_file)
        return bool(data) and data.get("version") == expected_version and data.get("pid") == proc.pid

    deadline = time.time() + timeout
    while time.time() < deadline:
        if ok():
            return True
        if proc.poll() is not None:
            return ok()
        sleep(0.3)
    return False


def run_once(argv, root=None, cfg=None, timeout=HEALTH_TIMEOUT, python=None):
    root, cfg = Path(root or ROOT), Path(cfg or config_dir())
    recover_if_broken(root)
    pending_file, health = cfg / "update_pending.json", cfg / "healthy.json"
    pending = read_json(pending_file)
    health.unlink(missing_ok=True)

    proc = subprocess.Popen([python or sys.executable, "-m", "jogwheel", *argv], cwd=str(root),
                            env={**os.environ, "JOGWHEEL_LAUNCHER": "1"})
    if pending:
        if wait_healthy(proc, pending.get("to"), health, timeout):
            pending_file.unlink(missing_ok=True)
            print(f"JogWheel: update to {pending.get('to')} confirmed.")
        else:
            reason = (f"it stopped with exit code {proc.returncode}" if proc.poll() is not None
                      else "it did not start in time")
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if restore_previous(root, cfg, pending, reason):
                pending_file.unlink(missing_ok=True)
                print(f"JogWheel: version {pending.get('to')} didn't start ({reason}). "
                      "Went back to the previous version.")
                return ROLLED_BACK
            pending_file.unlink(missing_ok=True)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 130


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    while True:
        result = run_once(argv)
        if result in (ROLLED_BACK, RESTART_CODE):
            continue
        return result


if __name__ == "__main__":
    sys.exit(main())
