#!/usr/bin/env python3
"""Build and sign the release zip using JOGWHEEL_RELEASE_KEY from the environment."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    seed = (os.environ.get("JOGWHEEL_RELEASE_KEY") or "").strip()
    if not seed:
        sys.exit("JOGWHEEL_RELEASE_KEY secret is not configured.")
    fd, tmp_path = tempfile.mkstemp(prefix="jw-rel-", suffix=".key")
    os.close(fd)
    kf = Path(tmp_path)
    try:
        kf.write_text(seed + "\n", encoding="utf-8")
        subprocess.run([sys.executable, "tools/build_release.py", "--key", str(kf)], check=True)
    finally:
        kf.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
