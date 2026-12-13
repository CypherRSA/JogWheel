"""Export a finished set to other DJ software / a USB drive.

To add a format: write a function `fn(items, set_name, out_dir, relative)` that
writes file(s) and returns their paths, then add it to FORMATS below.
Each item has the track fields plus 'export_path' (where the audio file ends up)
and 'n' (position, from 1).
"""
import re
import shutil
from pathlib import Path

from . import csv_list, m3u, rekordbox

FORMATS = [
    {"id": "m3u8", "label": "Playlist (.m3u8)", "status": "ready", "fn": m3u.write,
     "works_with": "VirtualDJ, Mixxx and most players",
     "after": "Drag the .m3u8 file into your DJ software, or use its playlist import."},
    {"id": "rekordbox_xml", "label": "rekordbox XML", "status": "ready", "fn": rekordbox.write,
     "works_with": "rekordbox",
     "after": "In rekordbox, point Preferences > Advanced > rekordbox xml at this file, then drag the "
              "playlist from the 'rekordbox xml' tree into your collection and export to USB "
              "(menu names vary by version). CDJs read rekordbox's own USB format, not this file."},
    {"id": "csv", "label": "Track list (.csv)", "status": "ready", "fn": csv_list.write,
     "works_with": "Excel, Sheets, printing",
     "after": "Opens in any spreadsheet."},
    {"id": "engine", "label": "Engine DJ", "status": "planned", "fn": None,
     "works_with": "Denon / Numark / Engine DJ", "after": ""},
    {"id": "serato", "label": "Serato crate", "status": "planned", "fn": None,
     "works_with": "Serato DJ", "after": ""},
    {"id": "traktor", "label": "Traktor", "status": "planned", "fn": None,
     "works_with": "Traktor Pro", "after": ""},
]
_BY_ID = {f["id"]: f for f in FORMATS}


def public_formats():
    return [{k: f[k] for k in ("id", "label", "status", "works_with")} for f in FORMATS]


def _same_file_contents(a, b):
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        with a.open("rb") as left, b.open("rb") as right:
            while True:
                left_chunk = left.read(1024 * 1024)
                right_chunk = right.read(1024 * 1024)
                if left_chunk != right_chunk:
                    return False
                if not left_chunk:
                    return True
    except OSError:
        return False


def safe_name(name):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip(" .")
    return cleaned[:100] or "Set"


def export_set(tracks, set_name, dest, fmt_id, copy_files=False, progress=None):
    fmt = _BY_ID.get(fmt_id)
    if not fmt or fmt["status"] != "ready":
        raise ValueError("That format isn't available yet.")
    dest = Path(dest).resolve()  # one canonical path, so relative playlist paths come out right
    if not dest.is_dir():
        raise ValueError("Pick a destination folder or drive first.")
    if not tracks:
        raise ValueError("The set is empty.")

    out_dir = dest / "JogWheel" / safe_name(set_name)
    if copy_files:
        need = sum(Path(t["path"]).stat().st_size for t in tracks)
        free = shutil.disk_usage(dest).free
        if need > free * 0.98:
            raise ValueError(f"Not enough space on the drive: need {need // 2**20} MB, "
                             f"{free // 2**20} MB free.")
    out_dir.mkdir(parents=True, exist_ok=True)

    items = []
    for n, t in enumerate(tracks, 1):
        src = Path(t["path"])
        if progress:
            progress(n - 1, len(tracks), src.name)
        if copy_files:
            target = out_dir / f"{n:02d} - {safe_name(src.stem)}{src.suffix}"
            if not target.exists() or not _same_file_contents(src, target):
                shutil.copy2(src, target)
            path = target
        else:
            path = src
        items.append({**t, "export_path": str(path.resolve()), "n": n})

    files = fmt["fn"](items, set_name, out_dir, copy_files)
    if progress:
        progress(len(tracks), len(tracks), "")
    note = fmt["after"]
    if not copy_files and dest != Path(items[0]["path"]).parent:
        note = ("The playlist points at the original files on this computer. Tick 'copy tracks' to make "
                "a drive that works on its own. ") + note
    return {"folder": str(out_dir), "files": [str(f) for f in files],
            "copied": len(items) if copy_files else 0, "note": note}
