#!/usr/bin/env python3
"""Sign any release file (zip or Windows .exe installer) using the Ed25519 release key."""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jogwheel import signing, update_key  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="Path to file to sign")
    ap.add_argument("--key", default=str(Path.home() / ".jogwheel-release.key"))
    args = ap.parse_args()

    target = Path(args.target).resolve()
    if not target.is_file():
        sys.exit(f"File not found: {target}")

    hex_seed = (os.environ.get("JOGWHEEL_RELEASE_KEY") or "").strip()
    if not hex_seed:
        keyfile = Path(args.key).expanduser()
        if not keyfile.exists():
            sys.exit(f"No signing key at {keyfile} and JOGWHEEL_RELEASE_KEY is unset.")
        hex_seed = keyfile.read_text(encoding="utf-8").strip()

    seed = bytes.fromhex(hex_seed)
    pub = signing.public_key(seed)
    if update_key.PUBLIC_KEY_HEX.strip().lower() != pub.hex():
        sys.exit("Public key mismatch with jogwheel/update_key.py")

    data = target.read_bytes()
    sig = signing.sign(seed, data)
    assert signing.verify(pub, data, sig), "Signature verification failed"
    sig_path = target.with_name(target.name + ".sig")
    sig_path.write_text(sig.hex() + "\n", encoding="utf-8")
    print(f"Signed {target.name} -> {sig_path.name}")


if __name__ == "__main__":
    main()
