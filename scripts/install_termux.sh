#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "Setting up JogWheel for Android (Termux)..."
pkg update -y
pkg install -y python ffmpeg git python-numpy

termux-setup-storage || true

if [ ! -d "$HOME/JogWheel" ]; then
    git clone https://github.com/CypherRSA/JogWheel.git "$HOME/JogWheel"
else
    cd "$HOME/JogWheel" && git pull --ff-only
fi

cd "$HOME/JogWheel"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || true

cat << 'LAUNCH' > "$HOME/start-jogwheel.sh"
#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/JogWheel"
python -m jogwheel
LAUNCH
chmod +x "$HOME/start-jogwheel.sh"

echo "Done! Run ~/start-jogwheel.sh to launch JogWheel, then open http://127.0.0.1:8765 in Chrome."
echo "In Chrome, tap the menu -> Add to Home screen to install it like an app."
