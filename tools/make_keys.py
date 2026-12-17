#!/usr/bin/env python3
"""Create the release-signing key pair. Run this ONCE, on your own computer.

  python tools/make_keys.py

The PRIVATE key goes in a file in your home folder. Never commit it, never share it,
and back it up somewhere safe and offline: without it you cannot publish updates.
The PUBLIC key (printed here) goes into jogwheel/update_key.py and is committed.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jogwheel import signing  # noqa: E402

path = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / ".jogwheel-release.key"
if path.exists():
    sys.exit(f"{path} already exists. Refusing to overwrite a signing key.")
seed, pub = signing.generate_keypair()
path.write_text(seed.hex() + "\n")
try:
    os.chmod(path, 0o600)
except OSError:
    pass
print(f"Private key saved to: {path}")
print("  -> keep it secret and back it up offline (USB stick in a drawer).\n")
print("Public key (put this in jogwheel/update_key.py as PUBLIC_KEY_HEX):\n")
print(f"  {pub.hex()}\n")
