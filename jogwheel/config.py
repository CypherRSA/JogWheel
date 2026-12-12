"""Saved settings (DJ profile etc). Lives outside the app folder so updates never touch it."""
import json

from . import platforms

DEFAULTS = {"dj_name": "", "city": "", "country": "", "onboarded": False, "last_folder": ""}


def _path():
    return platforms.config_dir() / "settings.json"


def load():
    data = dict(DEFAULTS)
    try:
        data.update(json.loads(_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return data


def save(data):
    merged = dict(DEFAULTS)
    merged.update({k: v for k, v in data.items() if k in DEFAULTS})
    _path().write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged
