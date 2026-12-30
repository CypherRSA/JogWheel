"""Musical key helpers: parsing tags, Camelot wheel, compatibility cost."""
import re

# pitch class (0=C) -> Camelot number
CAMELOT_MAJOR = {0: 8, 1: 3, 2: 10, 3: 5, 4: 12, 5: 7, 6: 2, 7: 9, 8: 4, 9: 11, 10: 6, 11: 1}
CAMELOT_MINOR = {0: 5, 1: 12, 2: 7, 3: 2, 4: 9, 5: 4, 6: 11, 7: 6, 8: 1, 9: 8, 10: 3, 11: 10}
NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_MAJOR_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_MINOR_NAMES = ["Cm", "C#m", "Dm", "Ebm", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm"]


def parse_key(text):
    """'8A', 'Am', 'F# minor', 'Bb' -> Camelot string like '8A', or None."""
    if not text:
        return None
    s = str(text).strip()
    m = re.match(r"^(\d{1,2})\s*([ABab])$", s)
    if m:
        n = int(m.group(1))
        return f"{n}{m.group(2).upper()}" if 1 <= n <= 12 else None
    s = s.replace("♯", "#").replace("♭", "b")
    if s:
        s = s[0].upper() + s[1:]
    m = re.match(r"^([A-G])([#b]?)\s*(minor|major|min|maj|m|M)?$", s)
    if not m:
        return None
    pc = NOTE_PC[m.group(1)] + {"#": 1, "b": -1, "": 0}[m.group(2)]
    pc %= 12
    minor = m.group(3) in ("minor", "min", "m")
    return f"{(CAMELOT_MINOR if minor else CAMELOT_MAJOR)[pc]}{'A' if minor else 'B'}"


def camelot_to_name(camelot):
    """'8A' -> 'Am' (what rekordbox and most software call it)."""
    if not camelot:
        return ""
    n, letter = int(camelot[:-1]), camelot[-1]
    table = CAMELOT_MAJOR if letter == "B" else CAMELOT_MINOR
    names = _MAJOR_NAMES if letter == "B" else _MINOR_NAMES
    for pc, num in table.items():
        if num == n:
            return names[pc]
    return ""



def _cam_shift(n, delta):
    return ((n - 1 + delta) % 12) + 1


def harmonic_targets(key):
    """Return Mixed In Key-style harmonic mixing targets for a Camelot key (1A..12B)."""
    if not isinstance(key, str) or len(key) < 2 or key[-1] not in ("A", "B"):
        return None
    try:
        n = int(key[:-1])
    except ValueError:
        return None
    if not 1 <= n <= 12:
        return None
    letter = key[-1]
    other = "B" if letter == "A" else "A"
    diag_delta = -1 if letter == "A" else 1
    mood_delta = 3 if letter == "A" else -3
    return {
        "starting": f"{n}{letter}",
        "perfect": f"{n}{letter}",
        "minus1": f"{_cam_shift(n, -1)}{letter}",
        "plus1": f"{_cam_shift(n, 1)}{letter}",
        "energy_boost": f"{_cam_shift(n, 2)}{letter}",
        "scale_change": f"{n}{other}",
        "diagonal": f"{_cam_shift(n, diag_delta)}{other}",
        "jaws_mix": f"{_cam_shift(n, 7)}{letter}",
        "mood_shifter": f"{_cam_shift(n, mood_delta)}{other}",
    }


def key_cost(a, b):
    """(cost, label) for moving from Camelot key a to b. Lower is smoother."""
    if not a or not b:
        return 3.0, "key?"
    na, la = int(a[:-1]), a[-1]
    nb, lb = int(b[:-1]), b[-1]
    delta = (nb - na) % 12
    d = min(delta, 12 - delta)
    if la == lb:
        if d == 0:
            return 0.0, "same key"
        if d == 1:
            return 0.5, "smooth +/-1"
        if delta == 2:
            return 2.0, "energy boost (+2)"
        if delta == 10:
            return 2.0, "energy drop (-2)"
        if delta == 7:
            return 4.0 + d, "jaw's mix (+7)"
        return 4.0 + d, "CLASH"
    if d == 0:
        return 0.7, "scale change (rel maj/min)"
    if (la == "A" and delta == 11) or (la == "B" and delta == 1):
        return 3.0, "diagonal mix"
    if d == 1:
        return 3.0, "diagonal (risky)"
    if (la == "A" and delta == 3) or (la == "B" and delta == 9):
        return 6.0 + d, "mood shifter"
    return 6.0 + d, "CLASH"
