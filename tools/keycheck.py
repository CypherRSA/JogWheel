#!/usr/bin/env python3
"""Compare key detectors on your own music. Read-only: it changes nothing.

  .venv/bin/python tools/keycheck.py ~/Music/1
  .venv/bin/python tools/keycheck.py ~/Music/1 --mixxx
  .venv/bin/python tools/keycheck.py ~/Music/1 --truth truth.csv --csv ~/keycheck.csv

For every track it shows the key from each source:
  tag  the key saved in the file's tags (Mixed In Key, rekordbox, store downloads)
  mx   Mixxx's own analysis (--mixxx; it reads a COPY of Mixxx's database)
  old  the detector JogWheel used before 0.4
  new  the new detector, with how sure it is

Marks next to a key compare it with the best reference for that track (truth file first, then
tag, then Mixxx):   =  same key    ~  mixes with it    X  clashes with it
A truth file is plain text, one track per line:  file name or title,camelot key   (e.g. "My Track.mp3,8A").

Over SSH from a phone, let it run in the background and read the result afterwards:
  nohup nice -n 10 .venv/bin/python tools/keycheck.py ~/Music/1 --mixxx > ~/keycheck.txt 2>&1 &
  cat ~/keycheck.txt
"""
import argparse
import csv
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jogwheel.core import analysis, keydetect  # noqa: E402
from jogwheel.core.keys import CAMELOT_MAJOR, CAMELOT_MINOR, parse_key  # noqa: E402


def mark(ref, got):
    """'=' same key, '~' mixes with it, 'X' clashes, '' when there is nothing to compare."""
    if not ref or not got:
        return ""
    if ref == got:
        return "="
    return "~" if keydetect.compatible(ref, got) else "X"


def mixxx_id_to_camelot(key_id):
    """Mixxx numbers its keys 1-12 major then 13-24 minor, each from C upwards in semitones."""
    try:
        n = int(key_id)
    except (TypeError, ValueError):
        return None
    if not 1 <= n <= 24:
        return None
    pc = (n - 1) % 12
    return f"{CAMELOT_MAJOR[pc]}B" if n <= 12 else f"{CAMELOT_MINOR[pc]}A"


def default_mixxx_db():
    for p in (Path.home() / ".mixxx" / "mixxxdb.sqlite",
              Path(os.environ.get("LOCALAPPDATA", "")) / "Mixxx" / "mixxxdb.sqlite",
              Path.home() / "Library" / "Containers" / "org.mixxx.mixxx" / "Data" / "Library" / "Application Support" / "Mixxx" / "mixxxdb.sqlite"):
        if p.is_file():
            return p
    return None


def load_mixxx(db_path):
    """{real path: camelot key} from a COPY of Mixxx's library. Raises on any problem."""
    with tempfile.TemporaryDirectory() as d:
        copy = Path(d) / "mixxx-copy.sqlite"
        shutil.copy2(db_path, copy)
        con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT tl.location, l.key, l.key_id FROM library l "
                               "JOIN track_locations tl ON l.location = tl.id").fetchall()
        finally:
            con.close()
    out = {}
    for loc, text, key_id in rows:
        k = parse_key(text) if text else None
        out[os.path.realpath(loc)] = k or mixxx_id_to_camelot(key_id)
    return out


def load_truth(path):
    """{lower-case file name or title: camelot key} from a simple CSV file."""
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if len(row) >= 2 and not row[0].lstrip().startswith("#"):
                k = parse_key(row[1])
                if k:
                    out[row[0].strip().lower()] = k
    return out


def lookup_truth(truth, path, title):
    p = Path(path)
    for name in (p.name, p.stem, title or ""):
        if name and name.lower() in truth:
            return truth[name.lower()]
    return None


def reference(row):
    for src in ("truth", "tag", "mixxx"):
        if row.get(src):
            return src, row[src]
    return None, None


def summarise(rows):
    """Text lines: how often old/new agree with each kind of reference."""
    lines = []
    for src, label in (("truth", "your truth file"), ("tag", "file tags"), ("mixxx", "Mixxx")):
        have = [r for r in rows if r.get(src)]
        if not have:
            continue
        lines.append(f"vs {label} ({len(have)} tracks)")
        lines.append("          same  mixes  clash")
        for det in ("old", "new"):
            res = [mark(r[src], r.get(det)) for r in have if r.get(det)]
            if res:
                lines.append(f"  {det:<5}{res.count('='):>6}{res.count('~'):>7}{res.count('X'):>7}")
    both = [(r["old"], r["new"]) for r in rows if r.get("old") and r.get("new")]
    if both:
        same = sum(1 for a, b in both if a == b)
        mix = sum(1 for a, b in both if a != b and keydetect.compatible(a, b))
        lines.append(f"old and new: same {same}, mix {mix}, differ {len(both) - same - mix}")
    return lines


def fit(text, width):
    return text if len(text) <= width else text[:width - 1] + "~"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compare key detectors on your own music (read-only).")
    ap.add_argument("inputs", nargs="+", help="folders and/or audio files")
    ap.add_argument("--mixxx", nargs="?", const="auto", metavar="DB", help="also read Mixxx's keys (path optional)")
    ap.add_argument("--truth", metavar="CSV", help="file,camelot lines for tracks whose key you know")
    ap.add_argument("--csv", metavar="OUT", help="also write every result to a CSV file")
    ap.add_argument("--limit", type=int, help="only look at the first N tracks")
    a = ap.parse_args(argv)

    files = analysis.collect(a.inputs)[:a.limit] if a.limit else analysis.collect(a.inputs)
    if not files:
        sys.exit("No audio files found.")
    mixxx = {}
    if a.mixxx:
        db = default_mixxx_db() if a.mixxx == "auto" else Path(a.mixxx).expanduser()
        try:
            if not db:
                raise FileNotFoundError("no Mixxx database found in the usual places")
            mixxx = load_mixxx(db)
            print(f"Mixxx: {sum(1 for v in mixxx.values() if v)} keys read from {db}")
        except Exception as e:
            print(f"Mixxx: could not read it ({e.__class__.__name__}: {e}). Carrying on without it.")
    truth = load_truth(a.truth) if a.truth else {}

    rows, t_old, t_new = [], [], []
    print(f"{len(files)} tracks. Marks: = same  ~ mixes  X clash\n")
    for i, f in enumerate(files, 1):
        tags = analysis.read_tags(f)
        row = {"file": str(f), "title": tags["title"] or f.stem, "tag": tags["key"],
               "mixxx": mixxx.get(os.path.realpath(f)), "truth": lookup_truth(truth, f, tags["title"]),
               "old": None, "new": None, "conf": None, "alts": ""}
        try:
            y, sr, _ = analysis.load_segment(f)
            t0 = time.time(); row["old"] = analysis.classic_key(y, sr); t_old.append(time.time() - t0)
            t0 = time.time(); r = keydetect.detect_key(y, sr); t_new.append(time.time() - t0)
            if r:
                row["new"], row["conf"] = r["key"], r["conf"]
                row["alts"] = " ".join(k for k, _ in r["alts"][1:])
        except Exception as e:
            print(f"{i:>2} {fit(row['title'], 30)}\n   could not read: {e.__class__.__name__}")
            rows.append(row)
            continue
        rows.append(row)
        src, ref = reference(row)
        refs = f"ref {src[:5]} {ref}" if ref else "ref none"
        print(f"{i:>2} {fit(row['title'], 22):<22} {refs}")
        new = f"{row['new']}{mark(ref, row['new'])}" if row["new"] else "-"
        pct = f" {round(100 * row['conf'])}%" if row["conf"] is not None else ""
        alts = f" alt {row['alts']}" if row["alts"] else ""
        print(f"   old {row['old']}{mark(ref, row['old'])}  new {new}{pct}{alts}")
    print("\nSUMMARY")
    lines = summarise(rows)
    print("\n".join(lines) if lines else "No tags, Mixxx keys or truth file to compare against.\nUse --mixxx or --truth for a real check.")
    if t_old and t_new:
        print(f"avg time per track: old {sum(t_old) / len(t_old):.1f}s, new {sum(t_new) / len(t_new):.1f}s")
    if a.csv:
        with open(Path(a.csv).expanduser(), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "title", "truth", "tag", "mixxx", "old", "new", "new_conf", "new_alts"])
            for r in rows:
                w.writerow([r["file"], r["title"], r["truth"] or "", r["tag"] or "", r["mixxx"] or "",
                            r["old"] or "", r["new"] or "", r["conf"] if r["conf"] is not None else "", r["alts"]])
        print(f"wrote {a.csv}")


if __name__ == "__main__":
    main()
