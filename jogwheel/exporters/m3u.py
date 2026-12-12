import os
from pathlib import Path


def write(items, set_name, out_dir, relative):
    lines = ["#EXTM3U", f"#PLAYLIST:{set_name}"]
    for it in items:
        label = f"{it['artist']} - {it['name']}" if it.get("artist") else it["name"]
        lines.append(f"#EXTINF:{int(it.get('duration') or 0)},{label}")
        p = os.path.relpath(it["export_path"], out_dir) if relative else it["export_path"]
        lines.append(p.replace("\\", "/") if relative else p)
    path = Path(out_dir) / "playlist.m3u8"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [path]
