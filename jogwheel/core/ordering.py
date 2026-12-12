"""The set-building brain: cost model, ordering, and 'sets aside' tracks that don't fit."""
import math
import random
from dataclasses import dataclass

from .keys import key_cost

ENERGY_WEIGHT = 30.0
MAX_ASIDE_FRACTION = 0.30


@dataclass(frozen=True)
class Settings:
    max_shift: float = 6.0   # biggest tempo change (%) accepted when mixing
    key_weight: float = 1.0  # 1 = full harmonic mixing, 0 = ignore keys


def auto_settings(tracks):
    """Choose strictness from the music itself. Returns (Settings, explanation)."""
    bpms = sorted(t["bpm"] for t in tracks if t["bpm"])
    median = bpms[len(bpms) // 2] if bpms else 120
    if median <= 110:
        return (Settings(4.0, 0.5),
                "Slower, vocal-led material: tight tempo limit (4%), relaxed key matching.")
    return Settings(6.0, 1.0), "Dance material: standard tempo limit (6%), full key matching."


def tempo_note(tracks, s):
    vals = sorted(t["bpm"] for t in tracks if t["bpm"])
    if len(vals) < 2:
        return None
    groups = [[vals[0]]]
    for v in vals[1:]:
        if (v - groups[-1][-1]) / groups[-1][-1] * 100 > s.max_shift:
            groups.append([v])
        else:
            groups[-1].append(v)
    if len(groups) > 1:
        parts = ", ".join(f"~{sum(g) / len(g):.0f} BPM ({len(g)} tracks)" for g in groups)
        return f"Tempo groups: {parts}. Tracks in different groups are hard to mix into each other."
    return None


def assign_energy(tracks):
    """Loudness + brightness + rhythmic busyness -> 0..1, relative to this set."""
    if not tracks:
        return

    def norm(vals):
        lo, hi = min(vals), max(vals)
        return [0.5 if hi - lo < 1e-12 else (v - lo) / (hi - lo) for v in vals]

    r = norm([t["rms"] for t in tracks])
    c = norm([t["centroid"] for t in tracks])
    o = norm([t["onset"] for t in tracks])
    raw = [0.4 * a + 0.3 * b + 0.3 * d for a, b, d in zip(r, c, o)]
    for t, e in zip(tracks, norm(raw)):
        t["energy"] = e


def bpm_cost(a, b, s):
    if not a or not b:
        return 3.0, 0.0
    pct = min(abs(a * m - b) / b * 100 for m in (1.0, 2.0, 0.5))  # half/double time counts
    ms = s.max_shift
    return (pct * 0.8 if pct <= ms else ms * 0.8 + (pct - ms) * 3.0), pct


def transition_info(a, b, s):
    raw_kc, klabel = key_cost(a["key"], b["key"])
    bad_key = s.key_weight > 0 and raw_kc >= 3.0 and klabel != "key?"
    bc, pct = bpm_cost(a["bpm"], b["bpm"], s)
    bad_bpm = pct > s.max_shift
    notes, reasons = [], []
    if s.key_weight > 0:
        notes.append(klabel)
    if bad_key:
        reasons.append(f"key {klabel.lower()} ({a['key']} to {b['key']})")
    if bad_bpm:
        notes.append(f"BPM shift {pct:.0f}%")
        reasons.append(f"needs a {pct:.0f}% tempo change (limit {s.max_shift:.0f}%)")
    return {"cost": raw_kc * s.key_weight + bc, "notes": notes,
            "bad": bad_key or bad_bpm, "reasons": reasons}


def _targets(n, arc):
    out = []
    for i in range(n):
        x = i / (n - 1) if n > 1 else 0.5
        out.append(x if arc == "up" else 1 - x if arc == "down" else 1 - abs(2 * x - 1))
    return out


def _order_cost(order, T, en, tgt, ew):
    c = sum(T[order[i]][order[i + 1]] for i in range(len(order) - 1))
    return c + ew * sum((en[t] - tgt[i]) ** 2 for i, t in enumerate(order))


def optimise(tracks, arc, s, ew=ENERGY_WEIGHT, seed=7):
    n = len(tracks)
    if n <= 2:
        return list(range(n))
    T = [[transition_info(tracks[i], tracks[j], s)["cost"] if i != j else 0.0
          for j in range(n)] for i in range(n)]
    en = [t["energy"] for t in tracks]
    tgt = _targets(n, arc)
    rng = random.Random(seed)
    best_order, best_cost = None, float("inf")
    for r in range(min(200, max(12, 4000 // n))):
        order = sorted(range(n), key=lambda i: en[i], reverse=(arc == "down")) if r == 0 else rng.sample(range(n), n)
        cur = _order_cost(order, T, en, tgt, ew)
        improved = True
        while improved:
            improved = False
            for i in range(n):
                for j in range(i + 1, n):
                    order[i], order[j] = order[j], order[i]
                    c = _order_cost(order, T, en, tgt, ew)
                    if c < cur - 1e-9:
                        cur, improved = c, True
                    else:
                        order[i], order[j] = order[j], order[i]
                    cand = order[:]
                    cand.insert(j, cand.pop(i))
                    c = _order_cost(cand, T, en, tgt, ew)
                    if c < cur - 1e-9:
                        order, cur, improved = cand, c, True
        if cur < best_cost:
            best_order, best_cost = order[:], cur
    return best_order


def reorder(seq, arc, s):
    """Re-order exactly these tracks (nothing added or removed)."""
    if len(seq) < 2:
        return list(seq)
    assign_energy(seq)
    return [seq[i] for i in optimise(seq, arc, s)]


def seq_cost(seq, s):
    return sum(transition_info(seq[i], seq[i + 1], s)["cost"] for i in range(len(seq) - 1))


def _ok(a, b, s):
    return not transition_info(a, b, s)["bad"]


def _pick_offender(seq, bad_positions, s):
    """Of every track involved in a bad transition, pick the one that fits worst overall
    (fewest clean partners; ties broken by how much removing it improves the set)."""
    def partners(t):
        return sum(1 for o in seq if o is not t and (_ok(t, o, s) or _ok(o, t, s)))

    def gain(t):
        return seq_cost(seq, s) - seq_cost([x for x in seq if x is not t], s)

    involved = {id(seq[i]): seq[i] for i in bad_positions}
    involved.update({id(seq[i + 1]): seq[i + 1] for i in bad_positions})
    return min(involved.values(), key=lambda t: (partners(t), -gain(t)))


def auto_build(tracks, arc, s):
    """Best order found; tracks that can't mix cleanly are set aside, not forced in.
    Returns (ordered_tracks, aside) where aside is a list of (track, reason)."""
    active, aside = list(tracks), []
    max_aside = max(1, math.ceil(len(tracks) * MAX_ASIDE_FRACTION))
    while True:
        seq = reorder(active, arc, s)
        if len(seq) <= 3 or len(aside) >= max_aside:
            return seq, aside
        bad = [i for i in range(len(seq) - 1) if transition_info(seq[i], seq[i + 1], s)["bad"]]
        if not bad:
            return seq, aside
        t = _pick_offender(seq, bad, s)
        pos = seq.index(t)
        info = nb = None
        if pos > 0 and transition_info(seq[pos - 1], t, s)["bad"]:
            nb, info = seq[pos - 1], transition_info(seq[pos - 1], t, s)
        elif pos + 1 < len(seq):
            nb, info = seq[pos + 1], transition_info(t, seq[pos + 1], s)
        reason = f"doesn't mix with \"{nb['name']}\": " + "; ".join(info["reasons"]) if info else "doesn't fit"
        aside.append((t, reason))
        active = [x for x in active if x is not t]


def best_slot(seq, t, s):
    """Index where track t fits best in this running order."""
    return min(range(len(seq) + 1), key=lambda p: seq_cost(seq[:p] + [t] + seq[p:], s))
