#!/usr/bin/env bash
# One-time setup for Linux: private Python environment + app-menu launcher.
set -e
cd "$(dirname "$0")"

command -v python3 >/dev/null || { echo "Python 3 is required:  sudo apt install python3 python3-venv"; exit 1; }
python3 -m venv .venv || { echo "Missing venv support:  sudo apt install python3-venv"; exit 1; }
. .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt

command -v ffmpeg >/dev/null || echo "Tip: install ffmpeg so m4a/aac files can be read:  sudo apt install ffmpeg"

mkdir -p "$HOME/.local/share/applications"
sed "s|__DIR__|$PWD|g" jogwheel.desktop > "$HOME/.local/share/applications/jogwheel.desktop"
chmod +x run.sh
echo "Done. Start JogWheel from your app menu, or run ./run.sh"
