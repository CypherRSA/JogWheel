"""Reading tracks: tags first, audio analysis only for what's missing.

numpy/librosa are imported lazily so the rest of the app (and the tests)
work without them.
"""
import json
import os
import sys
from pathlib import Path

from .. import platforms
from .keys import CAMELOT_MAJOR, CAMELOT_MINOR, parse_key

AUDIO_EXT = {".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".aiff", ".aif"}
KEY_VERSION = 2       # bump when the key detector changes; cached estimates from older versions are refreshed
FALLBACK_KEY_CONF = 0.5  # confidence given to keys from the old detector, which never measured it
KS_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def parse_bpm(text):
    try:
        v = float(str(text).strip().split()[0])
        return v if 40 <= v <= 250 else None
    except (ValueError, IndexError):
        return None


def _tag_str(v):
    if hasattr(v, "text"):
        v = v.text
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    if isinstance(v, bytes):
        v = v.decode("utf-8", "ignore")
    return None if v is None else str(v)


def read_tags(path):
    """-> dict(key, bpm, title, artist, duration). Missing values are None."""
    out = {"key": None, "bpm": None, "title": None, "artist": None, "duration": None}
    try:
        import mutagen

        f = mutagen.File(str(path))
        if f is None:
            return out
        if getattr(f, "info", None) is not None:
            out["duration"] = getattr(f.info, "length", None)
        for k, v in (f.tags.items() if f.tags is not None else []):
            name, val = str(k).lower(), _tag_str(v)
            if name in ("tkey", "initialkey", "key") or name.endswith(":initialkey"):
                out["key"] = out["key"] or parse_key(val)
            elif name in ("tbpm", "bpm", "tmpo") or name.endswith(":bpm"):
                out["bpm"] = out["bpm"] or parse_bpm(val)
            elif name in ("tit2", "title", "\xa9nam"):
                out["title"] = out["title"] or val
            elif name in ("tpe1", "artist", "\xa9art"):
                out["artist"] = out["artist"] or val
    except Exception:
        pass
    return out


def estimate_bpm(y, sr, lo=75.0, hi=170.0):
    """Tempo from autocorrelation of the onset envelope (no 120 BPM prior).
    Folded into lo..hi; the mixing logic treats half/double time as equal."""
    import librosa

    hop = 128
    oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    oenv = oenv - oenv.mean()
    ac = librosa.autocorrelate(oenv)
    ac = ac / (ac[0] + 1e-9)
    fps = sr / hop

    def score_at(lag):
        s = 0.0
        for mult, w in ((1, 1.0), (2, 0.6), (4, 0.4)):
            i = int(round(lag * mult))
            if i < len(ac):
                s += w * ac[i]
        return s

    lag_min, lag_max = int(fps * 60.0 / hi), int(fps * 60.0 / lo)
    best_lag = max(range(lag_min, lag_max + 1), key=score_at)
    l = best_lag
    if 1 <= l < len(ac) - 1:
        a, b, c = ac[l - 1], ac[l], ac[l + 1]
        denom = a - 2 * b + c
        shift = 0.5 * (a - c) / denom if abs(denom) > 1e-12 else 0.0
        l = l + max(-1.0, min(1.0, shift))
    bpm = 60.0 * fps / l
    # Guard against dotted-quarter (3:2) locks on syncopated grooves (e.g. ~75 vs ~113 BPM).
    if bpm < 96.0 and bpm * 1.5 <= hi:
        alt_lag = int(round(l * 2.0 / 3.0))
        if lag_min <= alt_lag < len(ac) and ac[alt_lag] > 0.0:
            # Confirm the 3:2 faster tempo has a strong fundamental beat peak.
            if ac[alt_lag] >= 0.65 * max(ac[best_lag], 1e-9) and score_at(alt_lag) >= 0.72 * score_at(best_lag):
                l_alt = alt_lag
                if 1 <= l_alt < len(ac) - 1:
                    a, b, c = ac[l_alt - 1], ac[l_alt], ac[l_alt + 1]
                    denom = a - 2 * b + c
                    shift = 0.5 * (a - c) / denom if abs(denom) > 1e-12 else 0.0
                    l_alt = l_alt + max(-1.0, min(1.0, shift))
                bpm = 60.0 * fps / l_alt
    while bpm < lo:
        bpm *= 2
    while bpm > hi:
        bpm /= 2
    return float(round(float(bpm), 1))


def _load_via_ffmpeg(path, offset, duration, sr):
    import os
    import subprocess
    import tempfile

    import librosa

    from .. import platforms
    ffmpeg_bin = platforms.ffmpeg_path()
    if not ffmpeg_bin:
        raise FileNotFoundError("ffmpeg executable not found.")
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "tmp.wav")
        res = subprocess.run(
            [ffmpeg_bin, "-v", "error", "-ss", str(offset), "-t", str(duration),
             "-i", str(path), "-ac", "1", "-ar", str(sr), "-y", out],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg ({res.returncode}): {(res.stderr or '').strip()[:160]}")
        try:
            y, _ = librosa.load(out, sr=sr, mono=True)
        except Exception:
            import numpy as _np
            from scipy.io import wavfile as _wf
            _, _raw = _wf.read(out)
            y = _raw.astype(_np.float32) / (32768.0 if _raw.dtype == _np.int16 else 1.0)
    return y, sr


def load_segment(path):
    """~90 s from the middle of the track, mono, 22.05 kHz. -> (samples, sample rate, full duration)."""
    import librosa

    sr = 22050
    try:
        dur = librosa.get_duration(path=str(path))
    except Exception:
        dur = 0
    offset = max(0.0, dur / 2 - 45) if dur else 0.0
    try:
        y, sr = librosa.load(str(path), sr=sr, mono=True, offset=offset, duration=90)
    except Exception:
        y, sr = _load_via_ffmpeg(path, offset, 90, sr)
    return y, sr, dur


def classic_key(y, sr):
    """The original estimate (a plain averaged chromagram against classical templates).
    Kept as a fallback and as the baseline that tools/keycheck.py compares against."""
    import librosa
    import numpy as np

    c = librosa.feature.chroma_stft(y=y, sr=sr, n_fft=4096, hop_length=2048).mean(axis=1)
    best = (-2.0, 0, False)
    for pc in range(12):
        rolled = np.roll(c, -pc)
        for minor, prof in ((False, KS_MAJOR), (True, KS_MINOR)):
            r = float(np.corrcoef(rolled, prof)[0, 1])
            if r > best[0]:
                best = (r, pc, minor)
    _, pc, minor = best
    return f"{(CAMELOT_MINOR if minor else CAMELOT_MAJOR)[pc]}{'A' if minor else 'B'}"


def estimate_key(y, sr):
    """Best key estimate available: the dance-music detector, or the old one if that fails.
    -> dict with key, key_conf (0..1), key_alts, key_v, key_engine"""
    r = None
    if os.environ.get("JOGWHEEL_KEY_ENGINE", "").strip().lower() != "classic":  # off-switch if ever needed
        try:
            from . import keydetect

            r = keydetect.detect_key(y, sr)
        except Exception:
            r = None
    if r:
        return {"key": r["key"], "key_conf": r["conf"], "key_alts": [list(a) for a in r["alts"]],
                "key_tuning": r["tuning"], "key_v": KEY_VERSION, "key_engine": "v2"}
    return {"key": classic_key(y, sr), "key_conf": FALLBACK_KEY_CONF, "key_v": KEY_VERSION,
            "key_engine": "classic"}


def analyse_audio(path, need_key, need_bpm):
    """~90 s from the middle of the track: energy features, plus key/BPM if needed."""
    import librosa
    import numpy as np

    y, sr, dur = load_segment(path)
    out = {
        "rms": float(np.mean(librosa.feature.rms(y=y))),
        "centroid": float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr))),
        "onset": float(np.mean(librosa.onset.onset_strength(y=y, sr=sr))),
    }
    if dur:
        out["duration"] = float(dur)
    if need_bpm:
        out["bpm"] = estimate_bpm(y, sr)
    if need_key:
        out.update(estimate_key(y, sr))
    return out


# ------------------------------------------------------------------- cache
def _cache_file():
    return platforms.cache_dir() / "analysis.json"


def load_cache():
    for p in (_cache_file(), Path.home() / ".cache" / "setsorter" / "cache.json"):  # old location
        try:
            return json.loads(p.read_text())
        except Exception:
            continue
    return {}


def save_cache(cache):
    try:
        from .. import platforms
        platforms.atomic_write_text(_cache_file(), json.dumps(cache, default=float))
    except Exception as e:
        print(f"(could not save cache: {e})", file=sys.stderr)


def _cache_key(path):
    st = path.stat()
    return f"v2|{path.resolve()}|{st.st_size}|{int(st.st_mtime)}"


def _key_is_stale(entry, tags):
    """A key we estimated ourselves with an older detector, and no tag overrides it."""
    return (not tags["key"]) and bool(entry.get("key")) and entry.get("key_v", 1) < KEY_VERSION


def needs_audio(path, cache, tags=None):
    """True when this track has to be analysed from its audio (slow); False when tags
    and/or the cache already give us everything."""
    path = Path(path)
    tags = tags if tags is not None else read_tags(path)
    entry = cache.get(_cache_key(path), {})
    return (not (tags["key"] or entry.get("key")) or not (tags["bpm"] or entry.get("bpm"))
            or "rms" not in entry or _key_is_stale(entry, tags))


def build_track(path, cache, tags=None):
    path = Path(path)
    ck = _cache_key(path)
    entry = cache.get(ck, {})
    tags = tags if tags is not None else read_tags(path)

    key, bpm = tags["key"], tags["bpm"]
    key_src = "tag" if key else None
    bpm_src = "tag" if bpm else None
    if not key and entry.get("key"):
        key, key_src = entry["key"], "detected"
    if not bpm and entry.get("bpm"):
        bpm, bpm_src = entry["bpm"], "detected"

    need_key, need_bpm = key is None or _key_is_stale(entry, tags), bpm is None
    if need_key or need_bpm or "rms" not in entry:
        res = analyse_audio(path, need_key, need_bpm)
        entry.update(res)
        if need_key and "key" in res:
            key, key_src = res["key"], "detected"
        if need_bpm and "bpm" in res:
            bpm, bpm_src = res["bpm"], "detected"
        cache[ck] = entry

    if key_src == "tag":
        key_conf = 1.0
    elif key_src == "detected":
        key_conf = entry.get("key_conf", FALLBACK_KEY_CONF)
    else:
        key_conf = None

    return {
        "path": str(path),
        "name": tags["title"] or path.stem,
        "artist": tags["artist"] or "",
        "duration": tags["duration"] or entry.get("duration") or 0,
        "key": key, "key_src": key_src, "key_conf": key_conf,
        "key_alts": entry.get("key_alts") if key_src == "detected" else None,
        "bpm": bpm, "bpm_src": bpm_src,
        "rms": entry["rms"], "centroid": entry["centroid"], "onset": entry["onset"],
    }


def collect(paths):
    files = []
    for p in paths:
        p = Path(p).expanduser()
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.suffix.lower() in AUDIO_EXT)
        elif p.is_file() and p.suffix.lower() in AUDIO_EXT:
            files.append(p)
    return files


TAG_BACKUP_FILE = platforms.cache_dir() / "tag_backups.json"


def _read_tag_backups():
    try:
        return json.loads(TAG_BACKUP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_tag_backups(data):
    try:
        TAG_BACKUP_FILE.parent.mkdir(parents=True, exist_ok=True)
        from .. import platforms
        platforms.atomic_write_text(TAG_BACKUP_FILE, json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def _apply_tag_values(p, key_str, bpm_int, clear_missing=False):
    import mutagen
    from mutagen.aiff import AIFF
    from mutagen.id3 import ID3, TKEY, TBPM, ID3NoHeaderError
    from mutagen.mp4 import MP4, MP4FreeForm

    ext = p.suffix.lower()
    if ext in (".aiff", ".aif"):
        audio = AIFF(str(p))
        if audio.tags is None:
            audio.add_tags()
        if key_str is not None:
            audio.tags.delall("TKEY")
            if key_str:
                audio.tags.add(TKEY(encoding=3, text=key_str))
        elif clear_missing:
            audio.tags.delall("TKEY")
        if bpm_int is not None:
            audio.tags.delall("TBPM")
            if bpm_int:
                audio.tags.add(TBPM(encoding=3, text=str(bpm_int)))
        elif clear_missing:
            audio.tags.delall("TBPM")
        audio.save()
    elif ext == ".mp3":
        try:
            tags = ID3(str(p))
        except ID3NoHeaderError:
            tags = ID3()
        if key_str is not None:
            tags.delall("TKEY")
            if key_str:
                tags.add(TKEY(encoding=3, text=key_str))
        elif clear_missing:
            tags.delall("TKEY")
        if bpm_int is not None:
            tags.delall("TBPM")
            if bpm_int:
                tags.add(TBPM(encoding=3, text=str(bpm_int)))
        elif clear_missing:
            tags.delall("TBPM")
        tags.save(str(p))
    elif ext in (".m4a", ".aac", ".mp4"):
        audio = MP4(str(p))
        if audio.tags is None:
            audio.add_tags()
        if key_str is not None:
            if key_str:
                audio.tags["----:com.apple.iTunes:initialkey"] = [MP4FreeForm(key_str.encode("utf-8"))]
            else:
                audio.tags.pop("----:com.apple.iTunes:initialkey", None)
        elif clear_missing:
            audio.tags.pop("----:com.apple.iTunes:initialkey", None)
        if bpm_int is not None:
            if bpm_int:
                audio.tags["tmpo"] = [int(bpm_int)]
            else:
                audio.tags.pop("tmpo", None)
        elif clear_missing:
            audio.tags.pop("tmpo", None)
        audio.save()
    else:
        audio = mutagen.File(str(p))
        if audio is None:
            raise ValueError(f"Writing tags isn't supported for {ext} files.")
        if audio.tags is None:
            audio.add_tags()
        if key_str is not None:
            if key_str:
                audio.tags["initialkey"] = [key_str]
            else:
                audio.tags.pop("initialkey", None)
        elif clear_missing:
            audio.tags.pop("initialkey", None)
        if bpm_int is not None:
            if bpm_int:
                audio.tags["bpm"] = [str(bpm_int)]
            else:
                audio.tags.pop("bpm", None)
        elif clear_missing:
            audio.tags.pop("bpm", None)
        audio.save()


def write_tags(path, key=None, bpm=None):
    """Backup existing tags and write detected key and/or BPM into the audio file safely."""
    p = Path(path)
    if not p.is_file():
        raise ValueError("Audio file no longer exists on disk.")
    prev = read_tags(p)
    backups = _read_tag_backups()
    sp = str(p.resolve())
    if sp not in backups:
        backups[sp] = {"key": prev.get("key") or "", "bpm": str(int(round(prev["bpm"]))) if prev.get("bpm") else ""}
        _write_tag_backups(backups)

    bpm_int = str(int(round(float(bpm)))) if bpm else None
    key_str = str(key).strip() if key else None
    _apply_tag_values(p, key_str, bpm_int, clear_missing=False)


def undo_tags(path):
    """Restore a track's previous key and BPM tags from backup."""
    p = Path(path)
    if not p.is_file():
        raise ValueError("Audio file no longer exists on disk.")
    backups = _read_tag_backups()
    sp = str(p.resolve())
    if sp not in backups:
        raise ValueError("No saved tag backup found for this file.")
    prev = backups.pop(sp)
    _apply_tag_values(p, prev.get("key") or "", prev.get("bpm") or "", clear_missing=True)
    _write_tag_backups(backups)
    return prev
