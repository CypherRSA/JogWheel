"""Artist-direct drops: curated, permission-only creator catalogs and MP3 downloads."""
import html
import json
import re
import shutil
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from .. import config, debug, platforms

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "drops.json"
CACHE_FILE = platforms.cache_dir() / "drops_cache.json"
CACHE_TTL = 60 * 60 * 12  # 12 hours
_CONV_LOCK = threading.Lock()


def load_registry():
    if not DATA_FILE.is_file():
        return {"note": "", "channels": []}
    reg = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    cache = _read_cache()
    for ch in reg.get("channels", []):
        c = cache.get(ch.get("id"))
        if c:
            ch["avatar"] = c.get("avatar", "")
            ch["count"] = c.get("count", 0)
    return reg


def get_channel(channel_id):
    for ch in load_registry().get("channels", []):
        if ch.get("id") == channel_id:
            return ch
    raise ValueError("That creator isn't in the approved drops list.")


def _read_cache():
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_cache(data):
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        platforms.atomic_write_text(CACHE_FILE, json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def _import_ytdlp():
    try:
        import yt_dlp
        return yt_dlp
    except ImportError:
        raise ValueError("yt-dlp isn't installed yet. Run ./install.sh to enable Channels.")


def _fetch_channel_avatar(channel_url):
    """Grab the channel's profile logo quickly from its public page."""
    try:
        req = urllib.request.Request(
            channel_url,
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36", "Accept-Language": "en-US,en;q=0.9"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            page = resp.read(600_000).decode("utf-8", errors="ignore")
        m = re.search(r'https://yt3\.(?:googleusercontent|ggpht)\.com/[A-Za-z0-9_\-=/]+', page)
        if m:
            return html.unescape(m.group(0))
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', page)
        if m:
            return html.unescape(m.group(1))
    except Exception:
        pass
    return ""


def fetch_catalog(channel_id, force=False):
    """Return channel logo, metadata, and full upload list (cached locally)."""
    ch = get_channel(channel_id)
    cache = _read_cache()
    cached = cache.get(channel_id)
    if cached and not force and cached.get("tracks") and (time.time() - cached.get("fetched_at", 0) < CACHE_TTL):
        return cached

    yt_dlp = _import_ytdlp()
    target = ch["url"].rstrip("/")
    if not target.endswith(("/videos", "/releases", "/streams")):
        target += "/videos"

    avatar = ""

    ydl_opts = {
        "extract_flat": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(target, download=False)

    if not info:
        raise ValueError("Couldn't reach this channel right now. Check your connection.")

    for t in reversed(info.get("thumbnails") or []):
        u = t.get("url") or ""
        if "yt3.ggpht.com" in u or "yt3.googleusercontent.com" in u or t.get("id") == "avatar_uncropped":
            avatar = u
            break
    if not avatar:
        avatar = _fetch_channel_avatar(ch["url"])

    def _flatten(items):
        for item in items or []:
            if not isinstance(item, dict):
                continue
            if item.get("entries"):
                yield from _flatten(item["entries"])
            elif item.get("id") and not str(item["id"]).startswith(("UC", "UU", "@")):
                yield item

    tracks = []
    seen = set()
    for entry in _flatten(info.get("entries")):
        vid = entry["id"]
        if vid in seen:
            continue
        seen.add(vid)
        thumbs = entry.get("thumbnails") or []
        thumb = thumbs[-1]["url"] if thumbs else f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
        tracks.append({
            "id": vid,
            "title": entry.get("title") or "Untitled track",
            "duration": entry.get("duration"),
            "upload_date": entry.get("upload_date") or "",
            "thumb": thumb,
        })

    if not tracks:
        raise ValueError("No uploads found on this channel.")

    payload = {
        "id": ch["id"],
        "name": ch["name"],
        "handle": ch.get("handle", ""),
        "blurb": ch.get("blurb", ""),
        "url": ch["url"],
        "avatar": avatar,
        "count": len(tracks),
        "fetched_at": int(time.time()),
        "tracks": tracks,
    }
    cache[channel_id] = payload
    _write_cache(cache)
    return payload


def _manifest_path(out_dir):
    return Path(out_dir) / ".jogwheel_drops.json"


def channel_out_dir(channel_id, dest_dir=""):
    ch = get_channel(channel_id)
    cfg = config.load()
    base_dir = dest_dir or cfg.get("drops_folder") or ""
    return (Path(base_dir).expanduser() / _safe_filename(ch["name"])) if base_dir else (platforms.music_dir() / "JogWheel Drops" / _safe_filename(ch["name"]))


def list_downloaded_map(channel_id, dest_dir=""):
    out_dir = channel_out_dir(channel_id, dest_dir)
    mp = _manifest_path(out_dir)
    if not mp.is_file():
        return {}
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
        return {vid: str((out_dir / fname).resolve()) for vid, fname in data.items() if (out_dir / fname).is_file()}
    except (OSError, ValueError):
        return {}


def list_downloaded(channel_id, dest_dir=""):
    return list(list_downloaded_map(channel_id, dest_dir).keys())


_PREVIEW_CACHE = {}
_PREVIEW_LOCK = threading.Lock()


def clear_preview_cache(video_id):
    with _PREVIEW_LOCK:
        _PREVIEW_CACHE.pop(video_id, None)


def resolve_preview_stream(channel_id, video_id, force=False):
    """Resolve a direct audio stream URL for an approved creator's track (cached 15 min)."""
    ch = get_channel(channel_id)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", str(video_id or "")):
        raise ValueError("Invalid track ID.")
    catalog = fetch_catalog(ch["id"], force=False)
    track = next((t for t in catalog["tracks"] if t["id"] == video_id), None)
    if not track:
        raise ValueError("That track isn't in this approved creator's catalog.")
    now = time.time()
    with _PREVIEW_LOCK:
        cached = _PREVIEW_CACHE.get(video_id)
        if not force and cached and now - cached["ts"] < 900:
            return cached
    yt_dlp = _import_ytdlp()
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    last_err = None
    for idx, clients in enumerate((["visionos", "web_safari"], ["mweb", "tv"], ["android_vr"])):
        opts = {
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 15,
            "extractor_args": {"youtube": {"player_client": clients}},
        }
        if idx > 0:
            time.sleep(0.8)
        cookie_file = platforms.config_dir() / "cookies.txt"
        if cookie_file.is_file():
            opts["cookiefile"] = str(cookie_file)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(watch_url, download=False)
            url = info.get("url") if isinstance(info, dict) else None
            if not url and isinstance(info, dict):
                fmts = [f for f in (info.get("formats") or []) if f.get("url") and f.get("acodec") != "none"]
                if fmts:
                    url = fmts[-1]["url"]
                    info = fmts[-1]
            if url:
                ext = (info.get("ext") or "webm").lower()
                ctype = "audio/mp4" if ext in ("m4a", "mp4") else "audio/webm"
                headers = dict(info.get("http_headers") or {})
                entry = {"url": url, "ctype": ctype, "headers": headers, "ts": now}
                with _PREVIEW_LOCK:
                    _PREVIEW_CACHE[video_id] = entry
                return entry
        except Exception as e:
            msg_e = str(e or "")
            if "Premieres in" in msg_e:
                raise ValueError("This upload hasn't premiered yet.")
            if last_err is None or "DRM" not in str(last_err):
                last_err = e
    msg = str(last_err or "")
    if "DRM" in msg:
        raise ValueError("This upload is DRM-protected by the rights holder and can't be previewed.")
    if "Premieres in" in msg:
        raise ValueError("This upload hasn't premiered yet.")
    raise ValueError("Couldn't start preview for this track right now.")


def _record_downloaded(out_dir, video_id, filename):
    mp = _manifest_path(out_dir)
    with _CONV_LOCK:
        try:
            data = json.loads(mp.read_text(encoding="utf-8")) if mp.is_file() else {}
        except (OSError, ValueError):
            data = {}
        data[video_id] = str(filename)
        try:
            platforms.atomic_write_text(mp, json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass


def _safe_filename(name):
    cleaned = re.sub(r'[\\/*?:"<>|]+', "", name).strip()
    return cleaned[:140] or "track"


def _convert_to_mp3(raw_file, mp3_file, title, artist, quality="0"):
    import subprocess
    ffmpeg_bin = platforms.ffmpeg_path() or "ffmpeg"
    cmd = [
        ffmpeg_bin, "-y", "-i", str(raw_file),
        "-vn", "-codec:a", "libmp3lame", "-q:a", str(quality or "0"),
        "-metadata", f"title={title}",
        "-metadata", f"artist={artist}",
        str(mp3_file),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise ValueError("MP3 conversion failed.")


def download_track(job, channel_id, video_id, dest_dir):
    """Download an approved creator's track and convert it to MP3."""
    ch = get_channel(channel_id)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", str(video_id or "")):
        raise ValueError("Invalid track ID.")

    catalog = fetch_catalog(channel_id, force=False)
    track = next((t for t in catalog["tracks"] if t["id"] == video_id), None)
    if not track:
        raise ValueError("That track isn't in this approved creator's catalog.")

    yt_dlp = _import_ytdlp()
    ff_bin = platforms.ffmpeg_path()
    if not ff_bin:
        hint = ("Reinstall JogWheel or install ffmpeg and add it to PATH."
                if platforms.OS == "windows"
                else "ffmpeg is required to save tracks as MP3: sudo apt install ffmpeg")
        raise ValueError(f"ffmpeg is required to save tracks as MP3. {hint}")

    cfg = config.load()
    mp3_q = str(cfg.get("mp3_quality") or "0")
    out_dir = Path(dest_dir).expanduser() if dest_dir else (platforms.music_dir() / "JogWheel Drops" / _safe_filename(ch["name"]))
    out_dir.mkdir(parents=True, exist_ok=True)

    job.update(5, 100, f"Downloading {track['title']}")
    watch_url = f"https://www.youtube.com/watch?v={video_id}"

    def _on_progress(d):
        if hasattr(job, "check"):
            job.check()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = int(10 + 70 * (done / total)) if total else 40
            job.update(min(pct, 80), 100, f"Downloading {track['title']}")
        elif d.get("status") == "finished":
            job.update(85, 100, "Converting to MP3…")

    import tempfile
    clean_title = _safe_filename(track["title"])
    mp3_file = out_dir / f"{clean_title}.mp3"
    with tempfile.TemporaryDirectory(prefix=f".jw_{video_id}_{uuid.uuid4().hex[:6]}_", dir=str(out_dir)) as tmp_dir:
        tmp_path = Path(tmp_dir)
        raw_tpl = str(tmp_path / "%(id)s.%(ext)s")
        client_profiles = [
            ["visionos", "web_safari"],
            ["mweb", "tv"],
            ["android_vr"],
        ]
        last_err = None
        raw_file = None
        for idx, clients in enumerate(client_profiles):
            ydl_opts = {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "outtmpl": raw_tpl,
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
                "cache_dir": str(tmp_path / "cache"),
                "ffmpeg_location": str(Path(ff_bin).parent),
                "socket_timeout": 20,
                "retries": 2,
                "fragment_retries": 2,
                "concurrent_fragment_downloads": 1,
                "extractor_args": {"youtube": {"player_client": clients}},
                "progress_hooks": [_on_progress],
            }
            if idx > 0:
                time.sleep(2.0 * idx)
            cookie_file = platforms.config_dir() / "cookies.txt"
            if cookie_file.is_file():
                ydl_opts["cookiefile"] = str(cookie_file)
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(watch_url, download=True)
                    raw_file = Path(ydl.prepare_filename(info))
                last_err = None
                break
            except Exception as e:
                if e.__class__.__name__ == "Cancelled":
                    raise
                msg_e = str(e or "")
                if "Premieres in" in msg_e:
                    raise ValueError("This upload hasn't premiered yet.")
                if last_err is None or not any(k in str(last_err) for k in ("DRM", "403", "Sign in to confirm", "not a bot")):
                    last_err = e
                debug.log("drops", f"Download attempt ({clients}) failed for {video_id}", e)
        if last_err is not None or raw_file is None:
            msg = str(last_err)
            if "DRM" in msg:
                raise ValueError("This upload is DRM-protected by the rights holder and can't be downloaded.")
            if "Premieres in" in msg:
                raise ValueError("This upload hasn't premiered yet.")
            if "403" in msg:
                raise ValueError("YouTube blocked this stream (403 Forbidden). It may be DRM-/region-restricted, rate-limited, or need a newer yt-dlp.")
            if "Sign in to confirm" in msg or "not a bot" in msg:
                raise ValueError("YouTube asked to verify this network (common on VPNs, shared IPs, or rapid downloads). Wait a few minutes, disconnect any VPN, or update yt-dlp.")
            if "Requested format is not available" in msg:
                raise ValueError("No downloadable audio format is available for this upload.")
            raise ValueError(msg[:180] or "Download failed.")

        if not raw_file.is_file():
            matches = [f for f in tmp_path.iterdir() if f.is_file()]
            if not matches:
                raise ValueError("Downloaded audio file wasn't found.")
            raw_file = matches[0]

        job.update(82, 100, f"Waiting to convert {track['title']}…")
        with _CONV_LOCK:
            job.update(88, 100, f"Converting {track['title']} to MP3…")
            _convert_to_mp3(raw_file, mp3_file, track["title"], ch["name"], quality=mp3_q)

    _record_downloaded(out_dir, video_id, mp3_file.name)
    job.update(100, 100, "Saved MP3")
    return {"folder": str(out_dir), "path": str(mp3_file.resolve()), "title": track["title"], "creator": ch["name"], "video_id": video_id}
