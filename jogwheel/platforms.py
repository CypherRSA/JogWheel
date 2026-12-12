"""Everything that differs between operating systems lives in this one file.

To port JogWheel to a new OS, this is the first file to touch. The rest of the
app (core engine, exporters, UI) only calls the functions below.
"""
import os
import re
import shutil
import sys
from pathlib import Path


def _detect():
    if "ANDROID_ARGUMENT" in os.environ or hasattr(sys, "getandroidapilevel"):
        return "android"
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "mac"
    return "linux"


OS = _detect()


def _app_dir(kind):
    home = Path.home()
    if OS == "windows":
        root = Path(os.environ.get("APPDATA" if kind == "config" else "LOCALAPPDATA", home))
        p = root / "JogWheel"
    elif OS == "mac":
        p = home / "Library" / ("Application Support" if kind == "config" else "Caches") / "JogWheel"
    else:  # linux (and a starting point for android)
        env = os.environ.get("XDG_CONFIG_HOME" if kind == "config" else "XDG_CACHE_HOME")
        base = Path(env) if env else home / (".config" if kind == "config" else ".cache")
        p = base / "jogwheel"
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_dir():
    return _app_dir("config")


def cache_dir():
    return _app_dir("cache")


def music_dir():
    for name in ("Music", "Documents"):
        p = Path.home() / name
        if p.is_dir():
            return p
    return Path.home()


def _drive_info(path, label):
    try:
        u = shutil.disk_usage(path)
        return {"path": str(path), "label": label, "free": u.free, "total": u.total}
    except OSError:
        return None


def _linux_drives():
    out = []
    try:
        lines = Path("/proc/mounts").read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        mp = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[1])
        if mp.startswith(("/media/", "/run/media/", "/mnt/")) and os.path.isdir(mp):
            info = _drive_info(mp, os.path.basename(mp))
            if info:
                out.append(info)
    return out


def _windows_drives():
    import ctypes
    import string

    out = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i):
            root = f"{letter}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(root) == 2:  # DRIVE_REMOVABLE
                info = _drive_info(root, root)
                if info:
                    out.append(info)
    return out


def _mac_drives():
    out = []
    vol = Path("/Volumes")
    if vol.is_dir():
        for p in vol.iterdir():
            if p.is_dir() and not p.is_symlink():
                info = _drive_info(p, p.name)
                if info:
                    out.append(info)
    return out


def removable_drives():
    """USB sticks / external drives currently plugged in."""
    try:
        if OS == "linux":
            return _linux_drives()
        if OS == "windows":
            return _windows_drives()
        if OS == "mac":
            return _mac_drives()
    except Exception:
        pass
    return []  # android: needs Storage Access Framework, see docs/PORTING.md
