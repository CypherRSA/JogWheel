"""Safe self-update from GitHub Releases. Standard library only.

An update is installed only if ALL of these pass, in this order, and nothing on disk is
touched until the last one:
  1. the release has a signature file, and the app has a signing key to check it with
  2. the downloaded zip is verified against that signature (Ed25519, offline key)
  3. the zip is unpacked safely (no escaping paths, links, or zip bombs)
  4. the new code is compiled and imported in a separate process, and reports the
     version it is supposed to be (and that it is newer than the current one)
  5. the swap keeps the old version as 'jogwheel.previous'; launcher.py rolls back
     automatically if the new version doesn't start properly

Settings and the analysis cache live outside the app folder, so updates never touch them.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import platforms, signing, update_key
from .version import GITHUB_REPO, VERSION

API = "https://api.github.com/repos/{repo}/releases/latest"
MAX_DOWNLOAD = 25 * 1024 * 1024
MAX_INSTALLER_DOWNLOAD = 150 * 1024 * 1024
MAX_UNPACKED = 100 * 1024 * 1024
MAX_FILES = 3000
SELFTEST_MODULES = ("jogwheel", "jogwheel.version", "jogwheel.server")
ALLOW_FILE_URLS = False  # switched on by the tests only


class UpdateError(Exception):
    """A problem described in words a DJ can act on."""


BLOCKED_MESSAGES = {
    "git": "This copy was installed with git. Run 'git pull' in the JogWheel folder to update.",
    "no_key": "Updates are switched off in this build because it has no signing key.",
    "unsigned": "This release has no signature file, so JogWheel won't install it automatically.",
    "read_only": "JogWheel can't write to its own folder, so it can't update itself.",
    "failed_before": "This version didn't start on this computer last time, so it was rolled back.",
}


# ----------------------------------------------------------------- basics
def parse_version(text):
    nums = [int(n) for n in re.findall(r"\d+", str(text).lstrip("vV").split("-")[0])][:3]
    return tuple(nums + [0] * (3 - len(nums)))


def _version_key(text):
    raw = str(text or "").lstrip("vV")
    base = parse_version(raw)
    if "-" not in raw:
        return (*base, 1, 0)
    pre = raw.split("-", 1)[1]
    nums = [int(n) for n in re.findall(r"\d+", pre)]
    return (*base, 0, nums[0] if nums else 0)


def update_channel():
    from . import config
    return "beta" if config.load().get("update_channel") == "beta" else "stable"


def is_newer(latest, current=None):
    return _version_key(latest) > _version_key(current or VERSION)


def configured(repo=GITHUB_REPO):
    return bool(re.match(r"^[\w.-]+/[\w.-]+$", repo)) and not repo.upper().startswith("OWNER/")


def signing_ready():
    return bool(re.fullmatch(r"[0-9a-fA-F]{64}", update_key.PUBLIC_KEY_HEX.strip()))


def app_root():
    return Path(__file__).resolve().parent.parent


def is_windows_installer_mode():
    return platforms.OS == "windows" and platforms.is_frozen()


def can_self_update(root=None):
    if is_windows_installer_mode():
        return True
    root = Path(root or app_root())
    return not (root / ".git").exists() and os.access(root, os.W_OK)


def _state(name):
    return platforms.config_dir() / name


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def previous_failure():
    return _read_json(_state("failed_update.json"))


def clear_failure():
    _state("failed_update.json").unlink(missing_ok=True)


# ----------------------------------------------------------------- network
def _get(url, timeout=20):
    if not (url.startswith("https://") or (ALLOW_FILE_URLS and url.startswith("file:"))):
        raise UpdateError("Refusing a download address that isn't secure (https).")
    req = urllib.request.Request(url, headers={"User-Agent": f"JogWheel/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout, context=platforms.ssl_context())


def _fetch_json(url):
    try:
        with _get(url) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("No release has been published yet.")
        if e.code in (403, 429):
            raise UpdateError("GitHub is limiting requests from your network. Try again in a few minutes.")
        raise UpdateError(f"GitHub answered with an error ({e.code}). Try again later.")
    except (urllib.error.URLError, OSError, TimeoutError):
        raise UpdateError("Couldn't reach GitHub. Check your internet connection.")
    except ValueError:
        raise UpdateError("GitHub sent something unexpected. Try again later.")


def _download(url, dest, max_bytes, progress=None, retries=3):
    for attempt in range(retries):
        try:
            with _get(url, timeout=30) as r, open(dest, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                if total > max_bytes:
                    raise UpdateError("The update file is larger than expected, so it was not downloaded.")
                done = 0
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > max_bytes:
                        raise UpdateError("The update file is larger than expected, so it was stopped.")
                    f.write(chunk)
                    if progress:
                        progress(done, total)
            return
        except UpdateError:
            raise
        except (urllib.error.URLError, OSError, TimeoutError):
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise UpdateError("Couldn't download the update. Check your internet connection and try again.")


def check(channel=None):
    """What's the latest release, and can this copy install it?"""
    ch = "beta" if (channel or update_channel()) == "beta" else "stable"
    base = {"current": VERSION, "configured": configured(), "signing_ready": signing_ready(),
            "can_self_update": can_self_update(), "git_checkout": (not is_windows_installer_mode()) and (app_root() / ".git").exists(),
            "previous_failure": previous_failure(), "newer": False, "signed": False,
            "can_install": False, "blocked": None, "channel": ch, "prerelease": False}
    if not base["configured"]:
        return {**base, "message": "Updates aren't set up yet: set GITHUB_REPO in jogwheel/version.py."}
    try:
        if ch == "beta":
            list_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=15"
            releases = _fetch_json(list_url)
            valid = [r for r in (releases or []) if isinstance(r, dict) and not r.get("draft") and r.get("tag_name")]
            if not valid:
                return {**base, "message": "No releases found yet."}
            data = max(valid, key=lambda r: _version_key(r.get("tag_name", "")))
        else:
            data = _fetch_json(API.format(repo=GITHUB_REPO))
    except UpdateError as e:
        return {**base, "message": str(e)}
    base["prerelease"] = bool(data.get("prerelease"))

    latest = data.get("tag_name", "")
    ver = latest.lstrip("vV")
    assets = {a.get("name"): a for a in data.get("assets", [])}
    win_mode = is_windows_installer_mode()
    pkg_name = f"JogWheel-Setup-{ver}.exe" if win_mode else f"jogwheel-{ver}.zip"
    pkg_a, sig_a = assets.get(pkg_name), assets.get(f"{pkg_name}.sig")
    newer = is_newer(latest)
    info = {**base, "latest": latest, "newer": newer, "signed": bool(pkg_a and sig_a),
            "installer_mode": win_mode,
            "notes": (data.get("body") or "")[:1500], "page": data.get("html_url"),
            "size": (pkg_a or {}).get("size"),
            "zip": (pkg_a or {}).get("browser_download_url"),
            "sig": (sig_a or {}).get("browser_download_url")}
    if newer:
        fail = base["previous_failure"]
        if base["git_checkout"]:
            info["blocked"] = "git"
        elif not base["signing_ready"]:
            info["blocked"] = "no_key"
        elif not info["signed"]:
            info["blocked"] = "unsigned"
        elif not base["can_self_update"]:
            info["blocked"] = "read_only"
        elif fail and fail.get("version") == ver:
            info["blocked"] = "failed_before"
        info["can_install"] = info["blocked"] is None
        info["blocked_message"] = BLOCKED_MESSAGES.get(info["blocked"], "")
    info["message"] = f"Version {latest} is available." if newer else "You're up to date."
    return info


# ----------------------------------------------------------------- verification
def extract_safely(zip_path, dest):
    """Unpack a zip only if it is sane: no escaping paths, no links, sensible size."""
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        raise UpdateError("The update file is damaged, so it was not installed.")
    dest = Path(dest).resolve()
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise UpdateError("The update contains too many files, so it was not installed.")
        total = 0
        for i in infos:
            name = i.filename
            parts = Path(name.replace("\\", "/")).parts
            if (name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name) or ".." in parts
                    or not (dest / name).resolve().is_relative_to(dest)):
                raise UpdateError("The update contains unsafe file paths, so it was not installed.")
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise UpdateError("The update contains links, so it was not installed.")
            total += i.file_size
            if total > MAX_UNPACKED:
                raise UpdateError("The update unpacks to an unexpected size, so it was not installed.")
        if zf.testzip() is not None:
            raise UpdateError("The update file is damaged, so it was not installed.")
        zf.extractall(dest)


def find_package_root(stage):
    stage = Path(stage)
    for c in [stage] + sorted(d for d in stage.iterdir() if d.is_dir()):
        if (c / "jogwheel" / "__init__.py").is_file():
            return c
    raise UpdateError("That download doesn't look like JogWheel, so it was not installed.")


_SELFTEST = r"""
import importlib, json, pathlib, sys
root = pathlib.Path('.').resolve()
for f in sorted((root / 'jogwheel').rglob('*.py')):
    compile(f.read_text(encoding='utf-8'), str(f), 'exec')
sys.path.insert(0, str(root))
for m in json.loads(sys.argv[1]):
    importlib.import_module(m)
import jogwheel.version as v
print(json.dumps({'version': v.VERSION}))
"""


def selftest(stage_root, expected_version, current_version=VERSION, timeout=90):
    """Try the new code in a separate process BEFORE installing it."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(stage_root)}
    try:
        r = subprocess.run([sys.executable, "-c", _SELFTEST, json.dumps(list(SELFTEST_MODULES))],
                           cwd=str(stage_root), env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise UpdateError("The new version didn't start in time, so it was not installed.")
    if r.returncode != 0:
        raise UpdateError("The new version failed its start-up check, so it was not installed. "
                          "Your current version is untouched.")
    try:
        got = json.loads(r.stdout.strip().splitlines()[-1])["version"]
    except (ValueError, KeyError, IndexError):
        raise UpdateError("The new version didn't report its version, so it was not installed.")
    if got != str(expected_version).lstrip("vV"):
        raise UpdateError(f"The download says it is version {got}, not {str(expected_version).lstrip('vV')}, "
                          "so it was not installed.")
    if not is_newer(got, current_version):
        raise UpdateError("That isn't newer than what you have, so it was not installed.")
    return got


# ----------------------------------------------------------------- installing
def swap_in(stage_root, root, old_version, new_version):
    """Put the new package in place, keeping the old one as jogwheel.previous.
    Two renames, so there is never a moment with no working copy to go back to."""
    root, stage_root = Path(root), Path(stage_root)
    pkg, prev, new = root / "jogwheel", root / "jogwheel.previous", root / "jogwheel.new"
    pending = _state("update_pending.json")

    shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(stage_root / "jogwheel", new)
    old_req = (root / "requirements.txt").read_text() if (root / "requirements.txt").exists() else ""
    new_req = (stage_root / "requirements.txt").read_text() if (stage_root / "requirements.txt").exists() else old_req
    shutil.rmtree(prev, ignore_errors=True)
    platforms.atomic_write_text(pending, json.dumps({"from": old_version, "to": new_version, "time": time.time()}))

    try:
        os.rename(pkg, prev)
    except OSError:
        pending.unlink(missing_ok=True)
        shutil.rmtree(new, ignore_errors=True)
        raise UpdateError("Couldn't replace the installed files (are they open or read-only?). "
                          "Nothing was changed.")
    try:
        os.rename(new, pkg)
    except OSError:
        os.rename(prev, pkg)
        pending.unlink(missing_ok=True)
        raise UpdateError("Couldn't put the new version in place. Your current version was kept.")

    if (root / "requirements.txt").exists():
        shutil.copy2(root / "requirements.txt", prev / "_requirements.txt")
    for name in ("requirements.txt", "README.md", "CHANGELOG.md"):
        if (stage_root / name).exists():
            shutil.copy2(stage_root / name, root / name)
    return {"from": old_version, "to": new_version, "backup": str(prev),
            "deps_changed": old_req.strip() != new_req.strip()}


class _Lock:
    def __init__(self):
        self.path = _state("update.lock")

    def __enter__(self):
        try:
            if self.path.exists() and time.time() - self.path.stat().st_mtime > 1800:
                self.path.unlink()  # stale lock from a crash
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise UpdateError("An update is already in progress.")
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


def download_and_apply(job, info, root=None):
    """The whole safe-update pipeline. Raises UpdateError (readable) if anything is off."""
    root = Path(root or app_root())
    if (not is_windows_installer_mode()) and (root / ".git").exists():
        raise UpdateError("This copy was installed with git. Run 'git pull' in the JogWheel folder instead.")
    if not signing_ready():
        raise UpdateError("Updates are switched off in this build because it has no signing key.")
    zip_url, sig_url, latest = info.get("zip"), info.get("sig"), str(info.get("latest", ""))
    if not (zip_url and sig_url):
        raise UpdateError("This release has no signature file, so JogWheel won't install it automatically.")
    ver = latest.lstrip("vV")

    with _Lock():
        tmp = Path(tempfile.mkdtemp(prefix="jogwheel-update-"))
        try:
            need = max(3 * int(info.get("size") or 0), 60 * 1024 * 1024)
            if shutil.disk_usage(tmp).free < need or shutil.disk_usage(root).free < need:
                raise UpdateError("Not enough free disk space to update safely.")

            dl_span = 80 if (info.get("installer_mode") or is_windows_installer_mode()) else 50

            def dl(done, total):
                job.update(5 + int(dl_span * done / total) if total else 10, 100, "Downloading the update")

            job.update(5, 100, "Downloading the update")
            zip_path, sig_path = tmp / "update.zip", tmp / "update.sig"
            _download(zip_url, zip_path, MAX_INSTALLER_DOWNLOAD if (info.get('installer_mode') or is_windows_installer_mode()) else MAX_DOWNLOAD, dl)
            _download(sig_url, sig_path, 4096)

            job.update(90 if (info.get("installer_mode") or is_windows_installer_mode()) else 60, 100, "Checking the signature")
            if not signing.verify_hex(update_key.PUBLIC_KEY_HEX, zip_path.read_bytes(),
                                      sig_path.read_text(encoding="utf-8", errors="ignore")):
                raise UpdateError("The update's signature did not match, so it was NOT installed. "
                                  "Nothing on your computer was changed.")

            if info.get("installer_mode") or is_windows_installer_mode():
                if not is_newer(ver, VERSION):
                    raise UpdateError("That isn't newer than what you have, so it was not installed.")
                upd_dir = platforms.cache_dir() / "updates"
                upd_dir.mkdir(parents=True, exist_ok=True)
                exe_dest = upd_dir / f"JogWheel-Setup-{ver}.exe"
                shutil.copy2(zip_path, exe_dest)
                platforms.atomic_write_text(
                    _state("pending_installer.json"),
                    json.dumps({"path": str(exe_dest), "version": ver, "time": time.time()}),
                    encoding="utf-8",
                )
                clear_failure()
                job.update(100, 100, "Ready to install on restart")
                return {
                    "from": VERSION,
                    "to": ver,
                    "installer": str(exe_dest),
                    "restart_supported": True,
                }

            job.update(70, 100, "Unpacking")
            stage = tmp / "stage"
            stage.mkdir()
            extract_safely(zip_path, stage)
            pkg_root = find_package_root(stage)

            job.update(80, 100, "Testing the new version before installing it")
            got = selftest(pkg_root, ver, VERSION)

            job.update(92, 100, "Installing")
            result = swap_in(pkg_root, root, VERSION, got)
            clear_failure()
            job.update(100, 100, "Done")
            result["restart_supported"] = os.environ.get("JOGWHEEL_LAUNCHER") == "1"
            return result
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def launch_pending_installer():
    """If a verified Windows installer was staged, launch it and return True."""
    state_file = _state("pending_installer.json")
    data = _read_json(state_file)
    if not data:
        return False
    exe = Path(str(data.get("path") or ""))
    if not exe.is_file():
        state_file.unlink(missing_ok=True)
        return False
    log_path = _state("update_install.log")
    params = f'/SILENT /SUPPRESSMSGBOXES /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS /LOG="{log_path}"'
    try:
        if os.name == "nt":
            import ctypes
            rc = ctypes.windll.shell32.ShellExecuteW(None, "open", str(exe), params, str(exe.parent), 1)
            if rc <= 32:
                return False
        else:
            subprocess.Popen(
                [str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
                close_fds=True,
            )
        state_file.unlink(missing_ok=True)
        return True
    except OSError:
        return False
