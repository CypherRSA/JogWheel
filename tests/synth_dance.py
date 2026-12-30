"""Synthetic dance tracks with a KNOWN key, for testing key detectors.

This is not real music, and it is written independently of the detector on purpose. It is
deliberately unkind: booming sub-bass, a kick tuned to a random pitch, noisy hats, plucky
or sustained bass lines, detuned synths, passing notes and several chord progressions.
Requires numpy only.
"""
import numpy as np

MAJOR_STEPS = [0, 2, 4, 5, 7, 9, 11]
MINOR_STEPS = [0, 2, 3, 5, 7, 8, 10]
PROGRESSIONS = {
    "major": [[0, 4, 5, 3], [0, 5, 3, 4], [1, 4, 0, 0], [0, 3, 0, 4], [0, 2, 3, 4]],
    "minor": [[0, 5, 2, 6], [0, 3, 4, 0], [0, 6, 5, 6], [0, 2, 5, 4], [0, 0, 3, 6]],
}


def _hz(midi, detune_cents):
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0) * 2.0 ** (detune_cents / 1200.0)


def _tone(freqs, t, harmonics, detune_spread=0.0, rng=None):
    out = np.zeros_like(t)
    for f in freqs:
        for k in range(1, harmonics + 1):
            ph = rng.uniform(0, 2 * np.pi) if rng is not None else 0.0
            out += np.sin(2 * np.pi * f * k * t + ph) / k
            if detune_spread:
                out += 0.6 * np.sin(2 * np.pi * f * k * (1 + detune_spread) * t + ph) / k
    return out


def make_track(tonic, mode, seed=0, seconds=60.0, sr=22050, bpm=None, detune_cents=None,
               bass_gain=None, pluck_bass=None, harmony=1.0, drums=1.0):
    """Return (audio float32, camelot-free truth as (tonic_pc, mode)). tonic 0=C ... 11=B."""
    rng = np.random.default_rng(seed * 1000 + tonic * 2 + (mode == "minor"))
    bpm = bpm or rng.uniform(110, 124)
    detune = rng.uniform(-35, 35) if detune_cents is None else detune_cents
    bass_gain = rng.uniform(0.8, 3.0) if bass_gain is None else bass_gain
    pluck = bool(rng.integers(0, 2)) if pluck_bass is None else pluck_bass
    n = int(seconds * sr)
    t = np.arange(n) / sr
    beat = 60.0 / bpm
    bar = 4 * beat
    steps = MAJOR_STEPS if mode == "major" else MINOR_STEPS
    prog = PROGRESSIONS[mode][int(rng.integers(0, len(PROGRESSIONS[mode])))]

    def degree_midi(deg, octave_base):
        octv, d = divmod(deg, 7)
        return octave_base + tonic + steps[d] + 12 * octv

    bass = np.zeros(n)
    chords = np.zeros(n)
    pad = np.zeros(n)
    lead = np.zeros(n)
    n_bars = int(seconds / bar) + 1
    for b in range(n_bars):
        s0, s1 = int(b * bar * sr), min(n, int((b + 1) * bar * sr))
        if s0 >= n:
            break
        deg = prog[b % len(prog)]
        tt = t[s0:s1]
        local = tt - tt[0]
        root = degree_midi(deg, 24)  # C1 region
        while root > 43:
            root -= 12
        while root < 28:
            root += 12
        # bass: sustained, or plucked on the off-beats, sometimes jumping an octave or to the fifth
        if pluck:
            env = np.zeros_like(local)
            for k in range(8):
                on = k * beat / 2
                e = np.exp(-(local - on) / 0.18) * (local >= on)
                env += e
            note = root
        else:
            env = np.minimum(1.0, local / 0.02) * np.minimum(1.0, (bar - local) / 0.05)
            note = root
        alt = root + (12 if rng.random() < 0.3 else (7 if rng.random() < 0.2 else 0))
        half = local < bar / 2
        f1, f2 = _hz(note, detune), _hz(alt, detune)
        bass[s0:s1] = env * (half * np.sin(2 * np.pi * f1 * tt) + (~half) * np.sin(2 * np.pi * f2 * tt)
                             + 0.3 * np.sin(2 * np.pi * 2 * f1 * tt))
        # chord: diatonic triad, sometimes with a 7th, sawtooth-ish, detuned, on a stab rhythm
        voicing = [degree_midi(deg, 48), degree_midi(deg + 2, 48), degree_midi(deg + 4, 48)]
        if rng.random() < 0.5:
            voicing.append(degree_midi(deg + 6, 48))
        stab = np.zeros_like(local)
        for k in range(8):
            on = k * beat / 2 if rng.random() < 0.7 else 0.0
            stab += np.exp(-(local - on) / 0.25) * (local >= on)
        chords[s0:s1] = stab * _tone([_hz(m, detune) for m in voicing], tt, 5, 0.004, rng)
        pad[s0:s1] = _tone([_hz(m + 12, detune) for m in voicing[:3]], tt, 3, 0.003, rng)
        # lead: random scale notes, with the odd out-of-key passing note
        for k in range(4):
            if rng.random() < 0.6:
                d = int(rng.integers(0, 7))
                m = degree_midi(d, 60) + (1 if rng.random() < 0.08 else 0)
                on = k * beat
                e = np.exp(-(local - on) / 0.3) * (local >= on) * (local < on + beat)
                lead[s0:s1] += e * np.sin(2 * np.pi * _hz(m, detune) * tt) * 0.5
    # drums: kick tuned to a random pitch, noisy 8th hats, claps
    kick = np.zeros(n)
    kf = rng.uniform(42, 62)
    for k in range(int(seconds / beat) + 1):
        s = int(k * beat * sr)
        m = min(n - s, int(0.35 * sr))
        if m <= 0:
            break
        tk = np.arange(m) / sr
        freq = kf + 110 * np.exp(-tk / 0.03)
        kick[s:s + m] += np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-tk / 0.12)
    hats = np.zeros(n)
    noise = rng.standard_normal(n)
    for k in range(int(seconds / beat * 2) + 1):
        s = int((k + 0.5) * beat / 2 * sr)
        m = min(n - s, int(0.05 * sr))
        if m <= 0:
            break
        hats[s:s + m] += noise[s:s + m] * np.exp(-np.arange(m) / sr / 0.012)
    hats = np.diff(hats, prepend=0.0)  # crude high-pass
    clap = np.zeros(n)
    for k in range(1, int(seconds / beat), 2):
        s = int(k * beat * sr)
        m = min(n - s, int(0.12 * sr))
        if m <= 0:
            break
        clap[s:s + m] += noise[s:s + m] * np.exp(-np.arange(m) / sr / 0.04)

    mix = (bass_gain * bass * 0.5 + harmony * (0.25 * rng.uniform(0.4, 1.4) * chords + 0.15 * pad + 0.6 * lead)
           + drums * (0.9 * kick + 0.25 * hats + 0.15 * clap) + 0.01 * rng.standard_normal(n))
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.9
    return mix.astype(np.float32), (tonic % 12, mode)
