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
}


def path():
    return platforms.config_dir() / "settings.json"


def load():
    p = path()
    if not p.exists():
        return dict(DEFAULTS)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(data):
    clean = {k: data.get(k, DEFAULTS[k]) for k in DEFAULTS}
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    platforms.atomic_write_text(p, json.dumps(clean, indent=2), encoding="utf-8")
    return clean


def reset():
    return save(dict(DEFAULTS))
