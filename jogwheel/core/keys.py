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


def key_cost(a, b):
    """(cost, label) for moving from Camelot key a to b. Lower is smoother."""
    if not a or not b:
        return 3.0, "key?"
    na, la = int(a[:-1]), a[-1]
    nb, lb = int(b[:-1]), b[-1]
    d = min((na - nb) % 12, (nb - na) % 12)
    if la == lb:
        if d == 0:
            return 0.0, "same key"
        if d == 1:
            return 0.5, "smooth +/-1"
        if d == 2:
            return 2.0, "energy lift +/-2"
        return 4.0 + d, "CLASH"
    if d == 0:
        return 0.7, "relative major/minor"
    if d == 1:
        return 3.0, "diagonal (risky)"
    return 6.0 + d, "CLASH"
