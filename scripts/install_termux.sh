#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "Setting up JogWheel for Android (Termux)..."
pkg update -y
pkg install -y python ffmpeg git python-numpy python-scipy libsndfile

termux-setup-storage || true

if [ ! -d "$HOME/JogWheel" ]; then
    git clone https://github.com/CypherRSA/JogWheel.git "$HOME/JogWheel"
else
    cd "$HOME/JogWheel" && git pull --ff-only
fi

cd "$HOME/JogWheel"

python -m pip install yt-dlp mutagen cffi lazy_loader audioread decorator joblib pooch msgpack typing_extensions
python -m pip install --no-deps librosa==0.10.2.post1 soundfile

SITE_PKG="$(python -c 'import site; print(site.getsitepackages()[0])')"

cat << 'SOXR' > "$SITE_PKG/soxr.py"
import numpy as np
from scipy.signal import resample as _sp_resample

def resample(x, in_rate, out_rate, quality="HQ"):
    x = np.asarray(x)
    if in_rate == out_rate:
        return x
    n_out = int(round(x.shape[0] * float(out_rate) / float(in_rate)))
    if n_out <= 0:
        return x[:0]
    return _sp_resample(x, n_out, axis=0).astype(x.dtype, copy=False)
SOXR

cat << 'NUMBA' > "$SITE_PKG/numba.py"
def jit(*args, **kwargs):
    def _wrap(fn):
        return fn
    return _wrap if (args and callable(args[0]) and len(args) == 1 and not kwargs) else _wrap

def njit(*args, **kwargs):
    return jit(*args, **kwargs)

def guvectorize(*args, **kwargs):
    return jit(*args, **kwargs)

def vectorize(*args, **kwargs):
    return jit(*args, **kwargs)

def stencil(*args, **kwargs):
    return jit(*args, **kwargs)
NUMBA

cat << 'LAUNCH' > "$HOME/start-jogwheel.sh"
#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/JogWheel"
python -m jogwheel
LAUNCH
chmod +x "$HOME/start-jogwheel.sh"

echo "Done! Run ~/start-jogwheel.sh to launch JogWheel, then open http://127.0.0.1:8765 in Chrome."
echo "In Chrome, tap the menu -> Add to Home screen to install it like an app."
