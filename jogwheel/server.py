"""Local web server: serves the UI and a small JSON API. Listens on 127.0.0.1 only."""
import json
import mimetypes
import os
import secrets
import threading
import time
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import config, debug, exporters, jobs, platforms, updater, version
from .core import analysis, drops, feedback, library, ordering

UI_DIR = Path(__file__).parent / "ui"
DATA_DIR = Path(__file__).parent / "data"
TOKEN = secrets.token_urlsafe(16)
LOCK = threading.RLock()


SAVE_KEY_MIN_CONF = 0.7  # estimated keys below this confidence are never written into music files


class Session:
    """The set currently being worked on (one DJ, one window)."""

    def __init__(self):
        self.tracks, self.seq, self.aside, self.skipped = [], [], [], []
        self.arc, self.settings, self.notes, self.folder = "up", ordering.Settings(), [], ""
        self.pinned = set()

    def view(self):
        rows, prev, flagged = [], None, 0
        for i, t in enumerate(self.seq, 1):
            note, bad, reasons = "Opener", False, []
            if prev:
                info = ordering.transition_info(prev, t, self.settings)
                note, bad, reasons = ", ".join(info["notes"]) or "-", info["bad"], info["reasons"]
                flagged += bad
            rows.append({"pos": i, "path": t["path"], "name": t["name"], "artist": t["artist"],
                         "key": t["key"], "key_src": t["key_src"], "key_conf": t.get("key_conf"),
                         "key_alts": t.get("key_alts"), "bpm": t["bpm"],
                         "bpm_src": t["bpm_src"], "energy": round(t.get("energy", 0.5), 3),
                         "note": note, "bad": bad, "reasons": reasons,
                         "pinned": t["path"] in self.pinned})
            prev = t
        return {"arc": self.arc, "rows": rows, "flagged": flagged, "notes": self.notes,
                "skipped": self.skipped, "folder": self.folder,
                "pinned_count": sum(1 for t in self.seq if t["path"] in self.pinned),
                "aside": [{"n": n, "path": t["path"], "name": t["name"], "key": t["key"],
                           "bpm": t["bpm"], "reason": r}
                          for n, (t, r) in enumerate(self.aside, 1)]}


S = Session()


# ------------------------------------------------------------------- actions
def _eta(times, remaining):
    """Seconds left, from the recent per-track times (the first track includes loading the
    audio engine, so it is left out once there are enough samples)."""
    if remaining <= 0:
        return 0
    if not times:
        return None
    recent = times[1:][-5:] if len(times) >= 3 else times
    return int(sum(recent) / len(recent) * remaining)


def _analyse_job(job, source):
    job.detail = {"stage": "scanning"}
    sources = source if isinstance(source, (list, tuple)) else [source]
    raw_files = analysis.collect(sources)
    seen, files = set(), []
    for f in raw_files:
        try:
            key = str(f.resolve())
        except OSError:
            key = str(f)
        if key not in seen:
            seen.add(key)
            files.append(f)
    if not files:
        raise ValueError("No audio files found in your selection.")
    folder = sources[0] if len(sources) == 1 and Path(sources[0]).expanduser().is_dir() else str(files[0].parent)
    cache, n = analysis.load_cache(), len(files)

    plans = []  # (file, tags, needs a full audio analysis?)
    for i, f in enumerate(files):
        job.check()
        job.update(i, n, f.name)
        try:
            tags = analysis.read_tags(f)
            plans.append((f, tags, analysis.needs_audio(f, cache, tags)))
        except OSError:
            plans.append((f, None, True))
    to_do = sum(1 for p in plans if p[2])
    job.detail = {"stage": "analysing", "found": n, "known": n - to_do, "new": to_do,
                  "analysed": 0, "index": 0, "current": "", "phase": "", "eta": None}

    tracks, skipped, times = [], [], []
    try:
        for i, (f, tags, needs) in enumerate(plans):
            job.check()
            job.update(i, n, f.name)
            job.detail.update(index=i + 1, current=f.name, phase="audio" if needs else "remembered")
            t0 = time.monotonic()
            try:
                tracks.append(analysis.build_track(f, cache, tags))
            except ImportError:
                skipped.append({"name": f.name, "error": "Audio analysis libraries aren't installed. Run install.sh."})
            except Exception as e:
                skipped.append({"name": f.name, "error": str(e)[:160] or "couldn't read this file"})
            if needs:
                times.append(time.monotonic() - t0)
                job.detail["analysed"] = len(times)
                job.detail["eta"] = _eta(times, to_do - len(times))
            if i % 5 == 4:
                analysis.save_cache(cache)
    finally:
        analysis.save_cache(cache)  # even if cancelled: what's done is remembered for next time
    if len(tracks) < 2:
        why_skip = skipped[0]["error"] if skipped else ""
        if why_skip:
            raise ValueError(f"Need at least 2 readable tracks to build a set. ({skipped[0]['name']}: {why_skip})")
        raise ValueError("Need at least 2 readable tracks to build a set.")

    job.detail = {"stage": "ordering", "count": len(tracks)}
    job.update(0, 1, "Finding the best order")
    cfg = config.load()
    arc = cfg.get("default_arc") if cfg.get("default_arc") in ("up", "down", "mountain") else "up"
    style = cfg.get("mixing_style", "auto")
    settings, why = ordering.auto_settings(tracks)
    if style == "strict":
        settings = ordering.Settings(max_shift=3.5, key_weight=1.3)
        why = "Strict harmonic & tempo mode (from Settings)."
    elif style == "flexible":
        settings = ordering.Settings(max_shift=8.0, key_weight=0.5)
        why = "Flexible BPM mode (from Settings)."
    seq, aside = ordering.auto_build(
        tracks, arc, settings, check=job.check,
        progress=lambda d, t: job.update(d, t, "Finding the best order"))
    with LOCK:
        S.tracks, S.seq, S.aside, S.skipped = tracks, seq, aside, skipped
        S.arc, S.settings, S.folder, S.pinned = arc, settings, folder, set()
        S.notes = [n_ for n_ in (why, ordering.tempo_note(tracks, settings)) if n_]
    cfg["last_folder"] = folder
    config.save(cfg)
    return S.view()


def _edit(body):
    cmd, a = body.get("cmd"), body.get("args", [])
    with LOCK:
        def pos(x):
            n = int(x)
            if not 1 <= n <= len(S.seq):
                raise ValueError(f"There is no track {n}.")
            return n - 1

        if cmd == "move":
            i, j = pos(a[0]), pos(a[1])
            S.seq.insert(j, S.seq.pop(i))
        elif cmd == "remove":
            if len(S.seq) <= 2:
                raise ValueError("A set needs at least 2 tracks.")
            t = S.seq.pop(pos(a[0]))
            S.pinned.discard(t["path"])
            S.aside.append((t, "removed by you"))
        elif cmd == "pin":
            t = S.seq[pos(a[0])]
            if t["path"] in S.pinned:
                S.pinned.remove(t["path"])
            else:
                S.pinned.add(t["path"])
        elif cmd == "write_tags":
            t = S.seq[pos(a[0])]
            if t["key_src"] != "detected" and t["bpm_src"] != "detected":
                raise ValueError("This track already has saved tags.")
            conf = t.get("key_conf")
            save_key = t["key_src"] == "detected" and (conf is None or conf >= SAVE_KEY_MIN_CONF)
            if not save_key and t["bpm_src"] != "detected":
                raise ValueError("The key is too uncertain to write into your file. Confirm it by ear first.")
            analysis.write_tags(t["path"], key=t["key"] if save_key else None,
                                bpm=t["bpm"] if t["bpm_src"] == "detected" else None)
            if save_key and t["key"]:
                t["key_src"] = "saved"
            if t["bpm_src"] == "detected" and t["bpm"]:
                t["bpm_src"] = "saved"
        elif cmd == "undo_tags":
            t = S.seq[pos(a[0])]
            prev = analysis.undo_tags(t["path"])
            if t["key_src"] == "saved":
                t["key_src"] = "tag" if prev.get("key") else "detected"
                if prev.get("key"):
                    t["key"] = prev["key"]
            if t["bpm_src"] == "saved":
                t["bpm_src"] = "tag" if prev.get("bpm") else "detected"
                if prev.get("bpm"):
                    t["bpm"] = float(prev["bpm"])
        elif cmd == "add":
            n = int(a[0])
            if not 1 <= n <= len(S.aside):
                raise ValueError("That track isn't in the set-aside list.")
            t, _ = S.aside.pop(n - 1)
            S.seq.insert(ordering.best_slot(S.seq, t, S.settings), t)
        elif cmd == "arc":
            if a[0] not in ("up", "down", "mountain"):
                raise ValueError("Energy must be up, down or mountain.")
            S.arc = a[0]
            fixed = {i for i, t in enumerate(S.seq) if t["path"] in S.pinned}
            S.seq = ordering.reorder(S.seq, S.arc, S.settings, pinned=fixed)
        elif cmd == "auto":
            fixed = {i for i, t in enumerate(S.seq) if t["path"] in S.pinned}
            S.seq = ordering.reorder(S.seq, S.arc, S.settings, pinned=fixed)
        else:
            raise ValueError("Unknown action.")
        return S.view()


def _export_job(job, tracks, name, dest, fmt, copy_files):
    def progress(done, total, message):
        job.check()
        job.update(done, total, message)

    return exporters.export_set(tracks, name, dest, fmt, copy_files, progress=progress)


def _list_dir(path):
    p = Path(path).expanduser() if path else platforms.music_dir()
    try:
        p = p.resolve()
        if not p.is_dir():
            p = p.parent if p.exists() else platforms.music_dir()
        dirs, files = [], []
        for e in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir():
                    dirs.append({"name": e.name, "path": str(e)})
                elif e.suffix.lower() in analysis.AUDIO_EXT:
                    st = e.stat()
                    files.append({"name": e.name, "path": str(e), "size": st.st_size})
            except OSError:
                pass
    except OSError as e:
        raise ValueError(f"Can't open that folder ({e.__class__.__name__}).")
    return {"path": str(p), "parent": str(p.parent) if p.parent != p else None, "dirs": dirs,
            "files": files, "audio": len(files),
            "home": str(Path.home()), "music": str(platforms.music_dir())}


def _state():
    return {"profile": config.load(), "version": version.VERSION, "os": platforms.OS,
            "formats": exporters.public_formats(), "today": date.today().isoformat(),
            "config_dir": str(platforms.config_dir()), "donate_url": version.DONATE_URL}


_HTTPD = None
_RESTART = {"wanted": False}
RESTART_CODE = 75  # tells launcher.py to start JogWheel again


def _request_restart():
    if os.environ.get("JOGWHEEL_LAUNCHER") != "1":
        raise ValueError("Close JogWheel and start it again to finish the update.")
    _RESTART["wanted"] = True
    threading.Timer(0.5, lambda: _HTTPD.shutdown()).start()
    return {"restarting": True}


def _write_health():
    """Tells launcher.py this version started properly (it rolls back an update otherwise)."""
    try:
        platforms.atomic_write_text(
            platforms.config_dir() / "healthy.json",
            json.dumps({"version": version.VERSION, "pid": os.getpid(), "time": time.time()}))
    except OSError:
        pass


def _allowed_audio(path_str):
    p = Path(path_str).resolve()
    if not p.is_file() or p.suffix.lower() not in analysis.AUDIO_EXT:
        return None
    sp = str(p)
    with LOCK:
        in_sess = any(str(Path(t["path"]).resolve()) == sp for t in S.seq) or any(str(Path(t["path"]).resolve()) == sp for t, _ in S.aside)
    if in_sess:
        return p
    if any(k.startswith(f"v2|{sp}|") for k in analysis.load_cache()):
        return p
    drops_roots = [platforms.music_dir() / "JogWheel Drops"]
    cfg_drops = config.load().get("drops_folder")
    if cfg_drops:
        drops_roots.append(Path(cfg_drops).expanduser())
    for root in drops_roots:
        try:
            if p.is_relative_to(root.resolve()):
                return p
        except OSError:
            pass
    return None


def _load_saved_set(set_id):
    saved = library.get_set(set_id)
    cache = analysis.load_cache()
    seq, aside, skipped, pinned = [], [], [], set()
    for item in saved.get("tracks") or []:
        p = Path(item["path"])
        if not p.is_file():
            skipped.append({"name": item.get("name", p.name), "error": "File moved or deleted"})
            continue
        t = analysis.build_track(p, cache)
        seq.append(t)
        if item.get("pinned"):
            pinned.add(t["path"])
    for item in saved.get("aside") or []:
        p = Path(item["path"])
        if p.is_file():
            aside.append((analysis.build_track(p, cache), item.get("reason", "saved aside")))
    analysis.save_cache(cache)
    if len(seq) < 2:
        raise ValueError("Need at least 2 existing tracks from this saved set.")
    all_t = seq + [t for t, _ in aside]
    ordering.assign_energy(all_t)
    settings, why = ordering.auto_settings(all_t)
    arc = saved.get("arc") if saved.get("arc") in ("up", "down", "mountain") else "up"
    with LOCK:
        S.tracks, S.seq, S.aside, S.skipped = all_t, seq, aside, skipped
        S.arc, S.settings, S.folder, S.pinned = arc, settings, saved.get("folder", ""), pinned
        S.notes = [n_ for n_ in (f"Loaded saved set: {saved['name']}", why) if n_]
    return S.view()


def _build_from_paths(paths):
    cache = analysis.load_cache()
    tracks = [analysis.build_track(Path(p), cache) for p in paths if Path(p).is_file()]
    analysis.save_cache(cache)
    if len(tracks) < 2:
        raise ValueError("Select at least 2 existing tracks.")
    cfg = config.load()
    arc = cfg.get("default_arc") if cfg.get("default_arc") in ("up", "down", "mountain") else "up"
    settings, why = ordering.auto_settings(tracks)
    seq, aside = ordering.auto_build(tracks, arc, settings)
    with LOCK:
        S.tracks, S.seq, S.aside, S.skipped = tracks, seq, aside, []
        S.arc, S.settings, S.folder, S.pinned = arc, settings, str(Path(tracks[0]["path"]).parent), set()
        S.notes = [n_ for n_ in (why, ordering.tempo_note(tracks, settings)) if n_]
    return S.view()


# ------------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "JogWheel"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _static(self, rel):
        target = (UI_DIR / rel).resolve()
        if not target.is_relative_to(UI_DIR.resolve()) or not target.is_file():
            return self._send(404, {"error": "Not found"})
        data = target.read_bytes()
        if rel == "index.html":
            data = data.replace(b"__TOKEN__", TOKEN.encode())
        self._send(200, data, mimetypes.guess_type(str(target))[0] or "application/octet-stream")

    def _proxy_remote_audio(self, stream):
        import urllib.request
        hdrs = {"User-Agent": "Mozilla/5.0"}
        hdrs.update(stream.get("headers") or {})
        rng = self.headers.get("Range")
        if rng:
            hdrs["Range"] = rng
        req = urllib.request.Request(stream["url"], headers=hdrs)
        with urllib.request.urlopen(req, timeout=20, context=platforms.ssl_context()) as resp:
            status = getattr(resp, "status", 200) or 200
            self.send_response(status)
            self.send_header("Content-Type", resp.headers.get("Content-Type") or stream.get("ctype") or "audio/webm")
            for h in ("Content-Length", "Content-Range", "Accept-Ranges"):
                val = resp.headers.get(h)
                if val:
                    self.send_header(h, val)
            if not resp.headers.get("Accept-Ranges"):
                self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _stream_audio(self, target):
        size = target.stat().st_size
        ctype = mimetypes.guess_type(str(target))[0] or "audio/mpeg"
        rng = self.headers.get("Range") or ""
        start, end, code = 0, size - 1, 200
        if rng.startswith("bytes="):
            parts = rng[6:].split("-", 1)
            if parts[0].isdigit():
                start = min(int(parts[0]), size - 1)
            if len(parts) > 1 and parts[1].isdigit():
                end = min(int(parts[1]), size - 1)
            code = 206
        length = max(0, end - start + 1)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with target.open("rb") as fh:
            fh.seek(start)
            rem = length
            while rem > 0:
                chunk = fh.read(min(65536, rem))
                if not chunk:
                    break
                self.wfile.write(chunk)
                rem -= len(chunk)

    def _route(self, method):
        if not self._host_ok():
            return self._send(403, {"error": "Forbidden"})
        url = urlparse(self.path)
        path = url.path
        if not path.startswith("/api/"):
            if method != "GET":
                return self._send(405, {"error": "Method not allowed"})
            return self._static("index.html" if path in ("/", "") else path.lstrip("/"))
        if path == "/api/drops/preview" and method == "GET":
            aq = {k: v[0] for k, v in parse_qs(url.query).items()}
            if aq.get("t") != TOKEN:
                return self._send(403, {"error": "Missing token."})
            cid = aq.get("channel_id", "").strip()
            vid = aq.get("video_id", "").strip()
            try:
                stream = drops.resolve_preview_stream(cid, vid)
                try:
                    return self._proxy_remote_audio(stream)
                except Exception as first_err:
                    debug.log("drops", f"Cached preview failed for {vid}, retrying fresh", first_err)
                    drops.clear_preview_cache(vid)
                    stream = drops.resolve_preview_stream(cid, vid, force=True)
                    return self._proxy_remote_audio(stream)
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception as e:
                debug.log("drops", "Preview stream failed", e)
                return self._send(502, {"error": "Preview stream failed."})
        if path == "/api/audio" and method == "GET":
            aq = {k: v[0] for k, v in parse_qs(url.query).items()}
            if aq.get("t") != TOKEN:
                return self._send(403, {"error": "Missing token."})
            target = _allowed_audio(aq.get("path", ""))
            if not target:
                return self._send(404, {"error": "Audio not found"})
            try:
                return self._stream_audio(target)
            except (BrokenPipeError, ConnectionResetError):
                return
        if path == "/api/health" and method == "GET":
            return self._send(200, {"app": "JogWheel", "version": version.VERSION})
        if self.headers.get("X-JW-Token") != TOKEN:
            return self._send(403, {"error": "Missing token. Reload the page."})
        body = {}
        if method == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"error": "Bad request"})
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            self._send(200, self._api(method, path[5:], q, body))
        except (ValueError, IndexError, KeyError) as e:
            self._send(400, {"error": str(e) if isinstance(e, ValueError) else "Bad request"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            debug.log("api", f"{method} {path} failed", e)
            self._send(500, {"error": f"Something went wrong: {e.__class__.__name__}"})

    def _api(self, method, route, q, body):
        if route == "state":
            return _state()
        if route == "profile" and method == "POST":
            cfg = config.load()
            for k in ("dj_name", "city", "country"):
                if k in body:
                    cfg[k] = str(body.get(k, cfg[k])).strip()[:80]
            for k in ("last_folder", "drops_folder"):
                if k in body:
                    cfg[k] = str(body.get(k, "")).strip()[:260]
            if body.get("default_arc") in ("up", "down", "mountain"):
                cfg["default_arc"] = body["default_arc"]
            if body.get("mixing_style") in ("auto", "strict", "flexible"):
                cfg["mixing_style"] = body["mixing_style"]
            if str(body.get("mp3_quality", "")) in ("0", "2"):
                cfg["mp3_quality"] = str(body["mp3_quality"])
            if "debug_mode" in body:
                cfg["debug_mode"] = bool(body["debug_mode"])
                if cfg["debug_mode"]:
                    debug.log("settings", "Detailed debug mode enabled")
            if "auto_check_updates" in body:
                cfg["auto_check_updates"] = bool(body["auto_check_updates"])
            if "update_channel" in body:
                cfg["update_channel"] = "beta" if body.get("update_channel") == "beta" else "stable"
            cfg["onboarded"] = True
            return config.save(cfg)
        if route == "debug":
            return debug.diagnostics()
        if route == "debug/clear-log" and method == "POST":
            if debug.LOG_FILE.is_file():
                debug.LOG_FILE.unlink()
            return {"ok": True}
        if route == "cache/clear" and method == "POST":
            return debug.clear_cache()
        if route == "app/reset" and method == "POST":
            with LOCK:
                S.tracks, S.seq, S.aside, S.skipped = [], [], [], []
                S.notes, S.folder = [], ""
            return debug.reset_app()
        if route == "fs":
            return _list_dir(q.get("path", ""))
        if route == "drives":
            return {"drives": platforms.removable_drives()}
        if route == "sources":
            return json.loads((DATA_DIR / "sources.json").read_text(encoding="utf-8"))
        if route == "drops":
            return drops.load_registry()
        if route == "drops/channel":
            cid = str(q.get("id", "")).strip()
            force = q.get("refresh") == "1"
            return drops.fetch_catalog(cid, force=force)
        if route == "drops/downloaded":
            cid = str(q.get("id", "")).strip()
            dest = str(q.get("dest", "")).strip()
            fmap = drops.list_downloaded_map(cid, dest)
            return {"downloaded": list(fmap.keys()), "files": fmap}
        if route == "drops/download" and method == "POST":
            cid = str(body.get("channel_id", "")).strip()
            vid = str(body.get("video_id", "")).strip()
            dest = str(body.get("dest", "")).strip()
            return {"job": jobs.start(drops.download_track, cid, vid, dest, kind="download").id}
        if route == "setsorter/start" and method == "POST":
            raw_paths = body.get("paths")
            if isinstance(raw_paths, list) and raw_paths:
                cleaned = [str(Path(str(x)).expanduser()) for x in raw_paths if str(x).strip() and Path(str(x)).expanduser().exists()]
                if not cleaned:
                    raise ValueError("None of the selected files or folders exist.")
                return {"job": jobs.start(_analyse_job, cleaned, kind="setsorter").id}
            folder = str(body.get("path", "")).strip()
            if not Path(folder).expanduser().is_dir():
                raise ValueError("That folder doesn't exist.")
            return {"job": jobs.start(_analyse_job, str(Path(folder).expanduser()), kind="setsorter").id}
        if route == "setsorter/view":
            return S.view()
        if route == "setsorter/edit" and method == "POST":
            return _edit(body)
        if route == "setsorter/build_paths" and method == "POST":
            return _build_from_paths(body.get("paths") or [])
        if route == "library/tracks":
            return {"tracks": library.list_my_tracks()}
        if route == "library/sets":
            return {"sets": library.list_sets()}
        if route == "library/sets/save" and method == "POST":
            with LOCK:
                return library.save_set(body.get("name"), S.arc, S.folder, S.seq, S.aside, S.pinned)
        if route == "library/sets/load" and method == "POST":
            return _load_saved_set(str(body.get("id", "")).strip())
        if route == "library/sets/delete" and method == "POST":
            return library.delete_set(str(body.get("id", "")).strip())
        if route == "export" and method == "POST":
            with LOCK:
                tracks = list(S.seq)
            name = str(body.get("name") or "JogWheel set")
            return {"job": jobs.start(_export_job, tracks, name, body.get("dest", ""),
                                      body.get("format", ""), bool(body.get("copy")), kind="export").id}
        if route == "jobs/active":
            return {"jobs": [j.to_status() for j in jobs.running()]}
        if route.startswith("jobs/"):
            parts = route.split("/")
            job = jobs.get(parts[1])
            if not job:
                raise ValueError("Unknown job.")
            if len(parts) == 3 and parts[2] == "cancel" and method == "POST":
                job.cancel()
            return job.to_status()
        if route == "update/check":
            return updater.check()
        if route == "update/apply" and method == "POST":
            if body.get("force"):
                updater.clear_failure()
            info = updater.check()
            if not info.get("can_install"):
                raise ValueError(updater.BLOCKED_MESSAGES.get(info.get("blocked"), "There is no update to install."))
            return {"job": jobs.start(lambda j: updater.download_and_apply(j, info), kind="update").id}
        if route == "feedback":
            if method == "POST":
                return feedback.submit_feedback(
                    body.get("category", "bug"),
                    body.get("title", ""),
                    body.get("details", ""),
                    body.get("contact", ""),
                    bool(body.get("include_diagnostics", True)),
                )
            return feedback.status()
        if route == "restart" and method == "POST":
            return _request_restart()
        if route == "quit" and method == "POST":
            if _HTTPD:
                threading.Timer(0.25, _HTTPD.shutdown).start()
            return {"quitting": True}
        raise ValueError("Unknown request.")

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")


def serve(port=8765, open_browser=True):
    global _HTTPD
    httpd = None
    for p in range(port, port + 20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit("Couldn't find a free port.")
    _HTTPD = httpd
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"JogWheel {version.VERSION} is running at {url}\nPress Ctrl+C to quit.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    _write_health()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBye.")
    finally:
        httpd.server_close()
    if _RESTART["wanted"] and updater.launch_pending_installer():
        return 0
    return RESTART_CODE if _RESTART["wanted"] else 0
