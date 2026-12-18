"""In-app bug reports and feature suggestions without requiring a GitHub account."""
import json
import os
import platform
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .. import config, debug, platforms, version

VALID_CATEGORIES = ("bug", "suggestion")
MAX_TITLE = 120
MAX_DETAILS = 4000
MAX_CONTACT = 120


def endpoint_url():
    """Return configured HTTPS feedback relay URL (env > settings.json > version.py)."""
    env_url = (os.environ.get("JOGWHEEL_FEEDBACK_URL") or "").strip()
    if env_url:
        return env_url
    try:
        cfg_url = str(config.load().get("feedback_url") or "").strip()
        if cfg_url:
            return cfg_url
    except Exception:
        pass
    return str(getattr(version, "FEEDBACK_URL", "") or "").strip()


def is_configured():
    url = endpoint_url()
    return url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost")


def scrub_text(text):
    """Mask local home directory and OS username in diagnostic text."""
    if not text:
        return ""
    out = str(text)
    home = str(Path.home())
    if home and len(home) > 2:
        out = out.replace(home, "~")
        out = out.replace(home.replace("\\", "/"), "~")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if user and len(user) >= 2:
        out = re.sub(rf"(?<=[/\\]){re.escape(user)}(?=[/\\:\s]|$)", "<user>", out)
    return out


def diagnostics_summary():
    """Build a privacy-scrubbed system and error summary."""
    ytdlp_ver = "not installed"
    try:
        import yt_dlp.version as yv
        ytdlp_ver = getattr(yv, "__version__", "unknown")
    except Exception:
        pass

    lines = [
        f"JogWheel: {version.VERSION} ({'bundled' if platforms.is_frozen() else 'source'})",
        f"OS: {platform.system()} {platform.release()} ({platform.machine()})",
        f"Python: {sys.version.split()[0]}",
        f"ffmpeg: {'found' if platforms.ffmpeg_path() else 'missing'}",
        f"yt-dlp: {ytdlp_ver}",
    ]
    log_tail = scrub_text(debug.tail_log(40)).strip()
    if log_tail:
        lines.append("")
        lines.append("Recent debug log:")
        lines.append(log_tail)
    return "\n".join(lines)


def format_report(category, title, details, contact="", include_diagnostics=True):
    """Format a human-readable report suitable for pasting or relay forwarding."""
    cat_label = "Bug report" if category == "bug" else "Feature suggestion"
    parts = [f"[{cat_label}] {title.strip()}", "", details.strip()]
    if contact and contact.strip():
        parts.extend(["", f"Contact: {contact.strip()}"])
    if include_diagnostics:
        parts.extend(["", "--- Diagnostics ---", diagnostics_summary()])
    return "\n".join(parts)


def status():
    return {"configured": is_configured(), "diagnostics": diagnostics_summary()}


def submit_feedback(category, title, details, contact="", include_diagnostics=True):
    """Validate and submit a report to the configured relay URL."""
    cat = str(category or "bug").strip().lower()
    if cat not in VALID_CATEGORIES:
        raise ValueError("Choose either Bug report or Feature suggestion.")

    clean_title = str(title or "").strip()[:MAX_TITLE]
    if len(clean_title) < 3:
        raise ValueError("Please enter a short summary (at least 3 characters).")

    clean_details = str(details or "").strip()[:MAX_DETAILS]
    if len(clean_details) < 5:
        raise ValueError("Please describe what happened or what you would like to see.")

    clean_contact = str(contact or "").strip()[:MAX_CONTACT]
    inc_diag = bool(include_diagnostics)
    diag = diagnostics_summary() if inc_diag else ""

    url = endpoint_url()
    if not is_configured():
        raise ValueError("Direct sending is not configured in this build yet. Use Copy report instead.")

    payload = {
        "app": "JogWheel",
        "version": version.VERSION,
        "category": cat,
        "title": clean_title,
        "details": clean_details,
        "contact": clean_contact,
        "diagnostics": diag,
        "formatted": format_report(cat, clean_title, clean_details, clean_contact, inc_diag),
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"JogWheel/{version.VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15, context=platforms.ssl_context()) as resp:
            if resp.status >= 400:
                raise ValueError(f"Feedback server returned an error ({resp.status}). Try again later.")
    except urllib.error.HTTPError as e:
        raise ValueError(f"Feedback server returned an error ({e.code}). Try again later.")
    except (urllib.error.URLError, OSError, TimeoutError):
        raise ValueError("Could not reach the feedback server. Check your internet connection or use Copy report.")

    return {"sent": True, "category": cat, "title": clean_title}
