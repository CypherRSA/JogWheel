"""Saved sets and analysed track library (My Tracks)."""
import json
import secrets
import time
from pathlib import Path

from .. import platforms
from . import analysis

SETS_FILE = platforms.config_dir() / "sets.json"


def _read_sets():
    if not SETS_FILE.is_file():
        return []
    try:
        data = json.loads(SETS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write_sets(sets):
    SETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    platforms.atomic_write_text(SETS_FILE, json.dumps(sets, indent=2), encoding="utf-8")


def list_sets():
    out = []
    for s in _read_sets():
        tracks = s.get("tracks") or []
        out.append({
            "id": s.get("id", ""),
            "name": s.get("name", "Untitled set"),
            "arc": s.get("arc", "up"),
            "folder": s.get("folder", ""),
            "saved_at": s.get("saved_at", 0),
            "count": len(tracks),
            "aside_count": len(s.get("aside") or []),
            "preview": [t.get("name", "") for t in tracks[:4]],
        })
    return out


def save_set(name, arc, folder, seq, aside, pinned_paths=None):
    clean_name = str(name or "").strip()[:80] or "Saved set"
    pinned_set = set(pinned_paths or [])
    sets = _read_sets()
    entry = {
        "id": secrets.token_hex(6),
        "name": clean_name,
        "arc": arc if arc in ("up", "down", "mountain") else "up",
        "folder": str(folder or ""),
        "saved_at": int(time.time()),
        "tracks": [
            {
                "path": t["path"],
                "name": t["name"],
                "artist": t.get("artist", ""),
                "key": t.get("key"),
                "bpm": t.get("bpm"),
                "pinned": t["path"] in pinned_set,
            }
            for t in seq
        ],
        "aside": [
            {"path": t["path"], "name": t["name"], "reason": r}
            for t, r in aside
        ],
    }
    sets.insert(0, entry)
    _write_sets(sets[:100])
    return entry


def get_set(set_id):
    for s in _read_sets():
        if s.get("id") == set_id:
            return s
    raise ValueError("Saved set not found.")


def delete_set(set_id):
    sets = [s for s in _read_sets() if s.get("id") != set_id]
    _write_sets(sets)
    return {"ok": True}


def list_my_tracks():
    """Return all previously analysed tracks still present on disk."""
    cache = analysis.load_cache()
    tracks = []
    seen = set()
    for ck, entry in cache.items():
        if not ck.startswith("v2|"):
            continue
        parts = ck.split("|")
        if len(parts) < 4:
            continue
        p = Path(parts[1])
        sp = str(p)
        if sp in seen or not p.is_file():
            continue
        seen.add(sp)
        try:
            tags = analysis.read_tags(p)
        except Exception:
            tags = {"title": p.stem, "artist": "", "key": None, "bpm": None, "duration": 0}
        key = tags.get("key") or entry.get("key")
        bpm = tags.get("bpm") or entry.get("bpm")
        tracks.append({
            "path": sp,
            "name": tags.get("title") or p.stem,
            "artist": tags.get("artist") or "",
            "folder": str(p.parent),
            "duration": tags.get("duration") or entry.get("duration") or 0,
            "key": key,
            "key_src": "tag" if tags.get("key") else ("detected" if entry.get("key") else None),
            "bpm": bpm,
            "bpm_src": "tag" if tags.get("bpm") else ("detected" if entry.get("bpm") else None),
        })
    tracks.sort(key=lambda t: (t["folder"].lower(), t["name"].lower()))
    return tracks
