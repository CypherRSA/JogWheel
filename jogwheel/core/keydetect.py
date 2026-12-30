"""Key detection tuned for dance music, written for slow laptops. Fully local.

Why not just average a chromagram (the old method)?
  * Bass and kick drums dominate it, and at low frequencies a short FFT cannot tell neighbouring
    notes apart, so the key gets pulled towards whatever the kick is tuned to.
  * Cheap chromagrams ignore tuning: a track a quarter-tone flat lands between two notes.
  * One set of "classical music" templates is a poor fit for house, so we average three.
  * It never says how sure it is, so a wild guess is treated like a fact.

What this does instead
  1. A long FFT (0.74 s) so low notes are resolved, and only real tonal PEAKS are used. Drums and
     noise are smears, not peaks, so they mostly drop out.
  2. Bass (50-250 Hz) and everything above are counted separately and then combined, because in
     house and techno the bass note is usually the tonic.
  3. The tuning of the track is estimated from the peaks and corrected for.
  4. Three families of key templates vote.
  5. The result carries a confidence, based on how clearly the best key beats genuinely different
     keys, and on whether different parts of the track agree.

Needs numpy only. Everything is deterministic.
"""
import math

import numpy as np

from .keys import CAMELOT_MAJOR, CAMELOT_MINOR

# ---- tunables (kept together so they can be tested and changed in one place) ----
N_FFT = 16384        # 0.74 s at 22050 Hz: resolves low notes
HOP = 4096
FMIN, FMAX = 50.0, 3500.0
SPLIT_HZ = 250.0     # bass band below this
BASS_WEIGHT = 0.8    # how much the bass note counts relative to the rest
REL_THRESH = 0.12    # a peak must reach this fraction of its band's loudest peak in that frame
PROM_MIN = 1.8       # ...and stand out this much from its neighbouring bins (tonal, not a smear)
PROM_SPAN = 6        # neighbouring bins either side used for that comparison
TEMPERATURE = 0.10   # turns template scores into probabilities (higher = less sure of itself)
MIN_TUNING_RELIABILITY = 0.15

# ---- 12-note templates, index 0 = tonic ----
KS_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
TEMPERLEY_MAJOR = [5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0]
TEMPERLEY_MINOR = [5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0]
# our own rule-of-thumb for dance music: tonic, fifth and third dominate, other scale notes help,
# chromatic notes barely count
DANCE_MAJOR = [1.0, 0.05, 0.35, 0.05, 0.75, 0.40, 0.05, 0.85, 0.05, 0.35, 0.10, 0.30]
DANCE_MINOR = [1.0, 0.05, 0.35, 0.75, 0.05, 0.40, 0.05, 0.85, 0.40, 0.05, 0.30, 0.10]
FAMILIES = {
    "krumhansl": (KS_MAJOR, KS_MINOR),
    "temperley": (TEMPERLEY_MAJOR, TEMPERLEY_MINOR),
    "dance": (DANCE_MAJOR, DANCE_MINOR),
}


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    v = v - v.mean()
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def _template_matrix(families=None):
    """(24, 12) per family: row k is the template for key k, where k = tonic + 12 * is_minor."""
    out = []
    for name in (families or FAMILIES):
        major, minor = FAMILIES[name]
        rows = []
        for mode_t in (major, minor):
            for pc in range(12):
                rows.append(_unit(np.roll(mode_t, pc)))
        out.append(np.array(rows))
    return out


_TEMPLATES = _template_matrix()


def camelot_of(k):
    """Key index (0-11 major, 12-23 minor, tonic = k % 12) -> Camelot code such as '8A'."""
    pc, minor = k % 12, k >= 12
    return f"{(CAMELOT_MINOR if minor else CAMELOT_MAJOR)[pc]}{'A' if minor else 'B'}"


def compatible(a, b):
    """True when two Camelot codes mix harmonically: same key, one step round the wheel, or the
    relative major/minor. This is the set that matters for mixing, so it is also what the
    confidence is measured against."""
    na, la, nb, lb = int(a[:-1]), a[-1], int(b[:-1]), b[-1]
    d = min((na - nb) % 12, (nb - na) % 12)
    return d == 0 or (d == 1 and la == lb)


def scores(chroma, templates=None):
    """Correlation of a 12-bin chroma with all 24 keys, averaged over the template families."""
    c = _unit(chroma)
    return np.mean([t @ c for t in (templates or _TEMPLATES)], axis=0)


def _as_mono(y):
    """Plain 1-D float32 samples, whatever came in: stereo is averaged, bad values are zeroed."""
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=int(np.argmin(y.shape)))  # the short axis is the channels
    return np.nan_to_num(y.reshape(-1), nan=0.0, posinf=0.0, neginf=0.0)


def _spectrogram(y, sr):
    y = _as_mono(y)
    if len(y) < N_FFT:
        y = np.pad(y, (0, N_FFT - len(y)))
    n = 1 + (len(y) - N_FFT) // HOP
    bin_hz = sr / N_FFT
    lo = max(1, int(math.floor(FMIN / bin_hz)))
    hi = min(N_FFT // 2, int(math.ceil(FMAX / bin_hz)) + 1)
    window = np.blackman(N_FFT).astype(np.float32)  # low side-lobes: a loud sub-bass won't hide the rest
    mag = np.empty((n, hi - lo), dtype=np.float32)
    for s in range(0, n, 48):  # in blocks, to keep memory small on a 4 GB laptop
        e = min(n, s + 48)
        seg = np.stack([y[i * HOP:i * HOP + N_FFT] for i in range(s, e)]) * window
        mag[s:e] = np.abs(np.fft.rfft(seg, axis=1))[:, lo:hi]
    return mag, lo, bin_hz


def _peaks(mag, lo, bin_hz, rel_thresh, prom_min):
    """Tonal peaks only: (frame, frequency in Hz, weight, is_bass)."""
    T, F = mag.shape
    inner = mag[:, 1:-1]
    cand = (inner > mag[:, :-2]) & (inner >= mag[:, 2:])
    split = min(max(int(round(SPLIT_HZ / bin_hz)) - lo, 1), F - 1)
    bmax, mmax = mag[:, :split].max(axis=1), mag[:, split:].max(axis=1)
    floor = 1e-3 * float(mag.max())
    thr = np.empty_like(mag)
    thr[:, :split] = (rel_thresh * bmax)[:, None]
    thr[:, split:] = (rel_thresh * mmax)[:, None]
    keep = cand & (inner >= thr[:, 1:-1]) & (inner > floor)
    t_idx, f_rel = np.nonzero(keep)
    f_idx = f_rel + 1
    if len(t_idx) == 0:
        return None
    # prominence: how much the peak stands out from the bins around it
    csp = np.concatenate([np.zeros((T, 1), dtype=np.float64), np.cumsum(mag, axis=1, dtype=np.float64)], axis=1)
    lo_i, hi_i = np.maximum(f_idx - PROM_SPAN, 0), np.minimum(f_idx + PROM_SPAN + 1, F)
    local = (csp[t_idx, hi_i] - csp[t_idx, lo_i] - mag[t_idx, f_idx]) / np.maximum(hi_i - lo_i - 1, 1)
    ok = mag[t_idx, f_idx] >= prom_min * (local + 1e-12)
    t_idx, f_idx = t_idx[ok], f_idx[ok]
    if len(t_idx) == 0:
        return None
    a = np.log(mag[t_idx, f_idx - 1] + 1e-12)
    b = np.log(mag[t_idx, f_idx] + 1e-12)
    c = np.log(mag[t_idx, f_idx + 1] + 1e-12)
    denom = a - 2 * b + c
    delta = np.where(np.abs(denom) > 1e-9, 0.5 * (a - c) / np.where(np.abs(denom) > 1e-9, denom, 1.0), 0.0)
    freq = (lo + f_idx + np.clip(delta, -0.5, 0.5)) * bin_hz
    is_bass = f_idx < split
    band_max = np.where(is_bass, bmax[t_idx], mmax[t_idx])
    weight = np.sqrt(mag[t_idx, f_idx] / (band_max + 1e-12))
    return t_idx, freq, weight, is_bass


def _estimate_tuning(midi, weight):
    """Offset of the track from A=440, in semitones (-0.5 .. 0.5), and how reliable it is."""
    z = np.sum(weight * np.exp(2j * np.pi * (midi - np.round(midi))))
    reliability = abs(z) / (float(weight.sum()) + 1e-12)
    return float(np.angle(z) / (2 * np.pi)), float(reliability)


def chroma_vectors(y, sr, rel_thresh=REL_THRESH, prom_min=PROM_MIN):
    """-> dict(bass=(T,12), mid=(T,12), tuning, reliability) or None when there is nothing tonal."""
    mag, lo, bin_hz = _spectrogram(y, sr)
    pk = _peaks(mag, lo, bin_hz, rel_thresh, prom_min)
    if pk is None:
        return None
    t_idx, freq, weight, is_bass = pk
    midi = 69.0 + 12.0 * np.log2(freq / 440.0)
    tuning, reliability = _estimate_tuning(midi, weight)
    if reliability < MIN_TUNING_RELIABILITY:
        tuning = 0.0
    x = np.mod(midi - tuning, 12.0)
    low = np.floor(x).astype(int)
    frac = x - low
    T = mag.shape[0]
    out = {}
    for name, mask in (("bass", is_bass), ("mid", ~is_bass)):
        flat = np.zeros(T * 12)
        for pc, wt in ((low % 12, 1.0 - frac), ((low + 1) % 12, frac)):
            flat += np.bincount(t_idx[mask] * 12 + pc[mask], weights=(weight * wt)[mask], minlength=T * 12)
        out[name] = flat.reshape(T, 12)
    out["tuning"], out["reliability"] = tuning, reliability
    return out


def _combine(bass, mid, bass_weight):
    b, m = bass.sum(axis=0), mid.sum(axis=0)
    bn = b / b.sum() if b.sum() > 0 else np.zeros(12)
    mn = m / m.sum() if m.sum() > 0 else np.zeros(12)
    return mn + bass_weight * bn


def detect_key(y, sr, bass_weight=BASS_WEIGHT, rel_thresh=REL_THRESH, prom_min=PROM_MIN,
               families=None, temperature=None):
    """Key of a mono signal. Returns None if there is nothing tonal to go on, else:
       key         Camelot code of the best key, e.g. '8A'
       conf        0..1, how far to trust it for MIXING (chance the true key is the one chosen or
                   one that mixes with it, discounted if parts of the track disagree)
       alts        up to three (camelot, probability) candidates, best first
       tuning      offset from A=440 in cents
       stability   share of the track's sections that agree with the answer"""
    v = chroma_vectors(y, sr, rel_thresh, prom_min)
    if v is None:
        return None
    total = _combine(v["bass"], v["mid"], bass_weight)
    if not np.any(total > 0):
        return None
    templates = _template_matrix(families) if families else None
    s = scores(total, templates)
    p = np.exp((s - s.max()) / (temperature or TEMPERATURE))
    p /= p.sum()
    best = int(np.argmax(s))
    best_c = camelot_of(best)
    order = np.argsort(-p)
    alts = [(camelot_of(int(k)), float(p[k])) for k in order[:3]]
    mix_conf = float(sum(p[k] for k in range(24) if compatible(camelot_of(k), best_c)))

    T = v["bass"].shape[0]
    n_chunks = max(1, min(6, T // 25))
    agree = 0
    for part in np.array_split(np.arange(T), n_chunks):
        c = _combine(v["bass"][part], v["mid"][part], bass_weight)
        if np.any(c > 0) and compatible(camelot_of(int(np.argmax(scores(c, templates)))), best_c):
            agree += 1
    stability = agree / n_chunks
    return {"key": best_c, "conf": round(mix_conf * (0.55 + 0.45 * stability), 3),
            "alts": [(k, round(q, 3)) for k, q in alts], "stability": round(stability, 2),
            "tuning": round(v["tuning"] * 100.0, 1), "engine": "v2"}
