#!/usr/bin/env python3
"""Build and sign the release zip for the version in jogwheel/version.py.

  python tools/build_release.py                 (uses ~/.jogwheel-release.key)
  python tools/build_release.py --key /path/to/key

Produces dist/jogwheel-X.Y.Z.zip and dist/jogwheel-X.Y.Z.zip.sig. Upload BOTH to the
GitHub release. See docs/RELEASING.md.
"""
import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jogwheel import signing, update_key  # noqa: E402
from jogwheel.version import VERSION  # noqa: E402


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout.decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=str(Path.home() / ".jogwheel-release.key"))
    ap.add_argument("--allow-dirty", action="store_true", help="build even with uncommitted changes")
    a = ap.parse_args()

    keyfile = Path(a.key).expanduser()
    if not keyfile.exists():
        sys.exit(f"No signing key at {keyfile}. Run: python tools/make_keys.py")
    seed = bytes.fromhex(keyfile.read_text().strip())
    pub = signing.public_key(seed)
    if update_key.PUBLIC_KEY_HEX.strip().lower() != pub.hex():
        sys.exit("jogwheel/update_key.py doesn't contain the public key for this private key.\n"
                 f"It should be:\n  {pub.hex()}\nFix it, commit, and run this again.")
    if git("status", "--porcelain").strip() and not a.allow_dirty:
        sys.exit("You have uncommitted changes. Commit them first so the release matches the repo.")

    files = sorted(f for f in git("ls-files", "-z").split("\0") if f)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    zpath = dist / f"jogwheel-{VERSION}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            p = ROOT / f
            info = zipfile.ZipInfo(f"jogwheel-{VERSION}/{f}", date_time=(2020, 1, 1, 0, 0, 0))
            info.external_attr = (0o100000 | (p.stat().st_mode & 0o777)) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    data = zpath.read_bytes()
    sig = signing.sign(seed, data)
    assert signing.verify(pub, data, sig), "self-check failed"
    sigpath = dist / (zpath.name + ".sig")
    sigpath.write_text(sig.hex() + "\n")
    print(f"Built   {zpath}  ({len(data) // 1024} KB, {len(files)} files)")
    print(f"Signed  {sigpath}")
    print(f"\nNext: create the GitHub release with tag v{VERSION} and upload BOTH files from dist/.")


if __name__ == "__main__":
    main()
