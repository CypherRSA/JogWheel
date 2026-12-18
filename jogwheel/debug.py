"""Detailed debug logging, system diagnostics, and safe cache/app reset."""
import os
import platform
import shutil
import sys
import time
import traceback
from pathlib import Path

from . import config, platforms, version

LOG_FILE = platforms.cache_dir() / "debug.log"
MAX_LOG_BYTES = 256 * 1024  # 256 KB


def enabled():
    try:
        return bool(config.load().get("debug_mode"))
    except Exception:
        return False


def log(area, message, exc=None):
    """Write a diagnostic line to debug.log when debug_mode is active."""
    if not enabled():
        return
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] [{area}] {message}"
    if exc is not None:
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
        line = f"{line}\n{tb}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.is_file() and LOG_FILE.stat().st_size > MAX_LOG_BYTES:
            tail = LOG_FILE.read_text(encoding="utf-8", errors="ignore")[-120_000:]
            LOG_FILE.write_text(tail, encoding="utf-8")
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def tail_log(max_lines=80):
    if not LOG_FILE.is_file():
        return ""
    try:
        lines = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[-max_lines:])
    except OSError:
        return ""


def _ytdlp_path():
    venv_bin = Path(sys.executable).resolve().parent / "yt-dlp"
    if venv_bin.is_file():
        return str(venv_bin)
    return shutil.which("yt-dlp") or ""


def diagnostics():
    """Return environment health, cache usage, and recent debug log output."""
    cdir = platforms.cache_dir()
    cache_files = []
    total_bytes = 0
    if cdir.is_dir():
        for f in sorted(cdir.iterdir()):
            if f.is_file():
                sz = f.stat().st_size
                total_bytes += sz
                cache_files.append({"name": f.name, "bytes": sz})

    return {
        "version": version.VERSION,
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "config_dir": str(platforms.config_dir()),
        "cache_dir": str(cdir),
        "cache_bytes": total_bytes,
        "cache_files": cache_files,
        "ffmpeg": platforms.ffmpeg_path() or "",
        "yt_dlp": _ytdlp_path(),
        "debug_mode": enabled(),
        "log_tail": tail_log(80),
    }


def clear_cache():
    """Delete cached analysis, channel catalogs, and debug log (never touches music)."""
    cdir = platforms.cache_dir()
    removed = 0
    if cdir.is_dir():
        for f in cdir.iterdir():
            if f.is_file():
                try:
                    f.unlink()
                    removed += 1
                except OSError:
                    pass
    return {"removed": removed}


def reset_app():
    """Clear caches and reset settings.json to factory defaults (never touches music)."""
    clear_cache()
    cfg = config.reset()
    return {"profile": cfg}
