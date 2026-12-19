"""User settings, stored in the OS config directory so updates don't wipe them."""
import json
from . import platforms

DEFAULTS = {
    "dj_name": "",
    "city": "",
    "country": "",
    "onboarded": False,
    "last_folder": "",
    "drops_folder": "",
    "default_arc": "up",
    "mixing_style": "auto",
    "mp3_quality": "0",
    "debug_mode": False,
    "max_concurrent_downloads": 3,
    "auto_check_updates": True,
    "update_channel": "stable",
}



def _clamp_downloads(val):
    try:
        n = int(val)
    except (TypeError, ValueError):
        n = 3
    return max(1, min(8, n))


def path():
    return platforms.config_dir() / "settings.json"


def load():
    p = path()
    if not p.exists():
        return dict(DEFAULTS)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        merged = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
        merged["max_concurrent_downloads"] = _clamp_downloads(merged.get("max_concurrent_downloads"))
        merged["auto_check_updates"] = bool(merged.get("auto_check_updates", True))
        merged["update_channel"] = "beta" if merged.get("update_channel") == "beta" else "stable"
        return merged
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(data):
    clean = {k: data.get(k, DEFAULTS[k]) for k in DEFAULTS}
    clean["max_concurrent_downloads"] = _clamp_downloads(clean.get("max_concurrent_downloads"))
    clean["auto_check_updates"] = bool(clean.get("auto_check_updates", True))
    clean["update_channel"] = "beta" if clean.get("update_channel") == "beta" else "stable"
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    platforms.atomic_write_text(p, json.dumps(clean, indent=2), encoding="utf-8")
    return clean


def reset():
    return save(dict(DEFAULTS))
