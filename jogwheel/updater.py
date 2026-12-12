"""Self-update from GitHub Releases. Standard library only.

Flow: check() -> compare with the latest release tag -> download_and_apply() replaces the
'jogwheel' package folder (backing up the old one). Your settings and analysis cache live in
separate folders, so updates never touch them.
"""
import json
import os
import re
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import platforms
from .version import GITHUB_REPO, VERSION

API = "https://api.github.com/repos/{repo}/releases/latest"


def parse_version(text):
    nums = [int(n) for n in re.findall(r"\d+", str(text).lstrip("vV").split("-")[0])][:3]
    return tuple(nums + [0] * (3 - len(nums)))


def is_newer(latest, current=VERSION):
    return parse_version(latest) > parse_version(current)


def configured(repo=GITHUB_REPO):
    return bool(re.match(r"^[\w.-]+/[\w.-]+$", repo)) and not repo.upper().startswith("OWNER/")


def app_root():
    return Path(__file__).resolve().parent.parent


def can_self_update(root=None):
    root = root or app_root()
    return not (root / ".git").exists() and os.access(root, os.W_OK)


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": f"JogWheel/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def check():
    base = {"current": VERSION, "configured": configured(), "can_self_update": can_self_update(),
            "git_checkout": (app_root() / ".git").exists()}
    if not base["configured"]:
        return {**base, "newer": False,
                "message": "Updates aren't set up yet: set GITHUB_REPO in jogwheel/version.py."}
    try:
        with _get(API.format(repo=GITHUB_REPO)) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return {**base, "newer": False, "message": f"Couldn't reach GitHub ({e.__class__.__name__}). "
                                                    "Check your internet connection."}
    latest = data.get("tag_name", "")
    newer = is_newer(latest)
    return {**base, "latest": latest, "newer": newer, "notes": (data.get("body") or "")[:1500],
            "page": data.get("html_url"), "zip": data.get("zipball_url"),
            "message": f"Version {latest} is available." if newer else "You're up to date."}


def apply_zip(zip_path, root=None, backup_root=None):
    """Replace <root>/jogwheel (and requirements.txt) with the contents of a release zip."""
    root = Path(root or app_root())
    backup_root = Path(backup_root or platforms.cache_dir() / "backups")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(zip_path) as z:
            for m in z.namelist():  # refuse paths that escape the folder
                if not (tmp / m).resolve().is_relative_to(tmp.resolve()):
                    raise ValueError("Update file looks unsafe, so it was not applied.")
            z.extractall(tmp)
        pkgs = list(tmp.glob("*/jogwheel/__init__.py")) or list(tmp.glob("jogwheel/__init__.py"))
        if not pkgs:
            raise ValueError("That download doesn't look like JogWheel.")
        new_root = pkgs[0].parent.parent

        old_pkg = root / "jogwheel"
        backup = backup_root / f"jogwheel-{VERSION}"
        if backup.exists():
            shutil.rmtree(backup)
        backup.parent.mkdir(parents=True, exist_ok=True)
        if old_pkg.exists():
            shutil.copytree(old_pkg, backup)

        old_req = (root / "requirements.txt").read_text() if (root / "requirements.txt").exists() else ""
        staging = root / "jogwheel.new"
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(new_root / "jogwheel", staging)
        if old_pkg.exists():
            shutil.rmtree(old_pkg)
        staging.rename(old_pkg)
        new_req = ""
        if (new_root / "requirements.txt").exists():
            new_req = (new_root / "requirements.txt").read_text()
            shutil.copy2(new_root / "requirements.txt", root / "requirements.txt")
        for extra in ("run.sh", "install.sh", "README.md", "CHANGELOG.md"):
            if (new_root / extra).exists():
                shutil.copy2(new_root / extra, root / extra)
    return {"backup": str(backup), "deps_changed": old_req.strip() != new_req.strip()}


def download_and_apply(job, zip_url):
    if not can_self_update():
        raise ValueError("This copy was installed with git. Run 'git pull' in the JogWheel folder instead.")
    job.update(0, 1, "Downloading update")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "update.zip"
        with _get(zip_url, timeout=60) as r, open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
        job.update(1, 2, "Installing update")
        return apply_zip(dest)
