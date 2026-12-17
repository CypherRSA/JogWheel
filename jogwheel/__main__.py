import argparse
import sys

from . import server, version


def main():
    ap = argparse.ArgumentParser(prog="jogwheel", description="JogWheel for DJs")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    ap.add_argument("--version", action="version", version=f"JogWheel {version.VERSION}")
    args = ap.parse_args()
    sys.exit(server.serve(args.port, open_browser=not args.no_browser))


if __name__ == "__main__":
    main()
