import csv
from pathlib import Path


def write(items, set_name, out_dir, relative):
    path = Path(out_dir) / "tracklist.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig so Excel reads accents
        w = csv.writer(f)
        w.writerow(["#", "Artist", "Title", "Key (Camelot)", "BPM", "Energy (1-10)", "File"])
        for it in items:
            w.writerow([it["n"], it.get("artist", ""), it["name"], it.get("key") or "",
                        f"{it['bpm']:.0f}" if it.get("bpm") else "",
                        round(1 + 9 * it.get("energy", 0.5)), it["export_path"]])
    return [path]
