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
        parts = ", ".join(f"~{sum(g) / len(g):.0f} BPM ({len(g)} track{'' if len(g) == 1 else 's'})" for g in groups)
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


KEY_UNSURE_BELOW = 0.55  # below this, a key reading is treated as a hint, not a fact


def _key_conf(track):
    """How far to trust a track's key (0..1). Keys from file tags, and tracks that carry no
    confidence at all, count as fully trusted."""
    c = track.get("key_conf")
    return 1.0 if c is None else max(0.0, min(1.0, float(c)))


def transition_info(a, b, s):
    raw_kc, klabel = key_cost(a["key"], b["key"])
    conf = min(_key_conf(a), _key_conf(b))
    unsure = conf < KEY_UNSURE_BELOW
    # a shaky key counts for less in the ordering, and can never flag or evict a track by itself
    key_w = s.key_weight * (0.5 + 0.5 * conf)
    bad_key = s.key_weight > 0 and raw_kc >= 3.0 and klabel != "key?" and not unsure
    bc, pct = bpm_cost(a["bpm"], b["bpm"], s)
    bad_bpm = pct > s.max_shift
    notes, reasons = [], []
    if s.key_weight > 0:
        notes.append(klabel)
        if unsure and raw_kc >= 3.0 and klabel != "key?":
            notes.append("key unsure, check by ear")
    if bad_key:
        reasons.append(f"key {klabel.lower()} ({a['key']} to {b['key']})")
    if bad_bpm:
        notes.append(f"BPM shift {pct:.0f}%")
        reasons.append(f"needs a {pct:.0f}% tempo change (limit {s.max_shift:.0f}%)")
    return {"cost": raw_kc * key_w + bc, "notes": notes,
            "bad": bad_key or bad_bpm, "reasons": reasons}


def _targets(n, arc):
    out = []
    for i in range(n):
        x = i / (n - 1) if n > 1 else 0.5
        out.append(x if arc == "up" else 1 - x if arc == "down" else 1 - abs(2 * x - 1))
    return out


class _Matrix:
    """Pairwise transition cost and 'bad' flags, worked out once per set."""

    def __init__(self, tracks, s):
        n = len(tracks)
        self.cost = [[0.0] * n for _ in range(n)]
        self.bad = [[False] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if i != j:
                    info = transition_info(tracks[i], tracks[j], s)
                    self.cost[i][j], self.bad[i][j] = info["cost"], info["bad"]


MOVE_WINDOW = 6  # how far a track may be nudged by an 'insert' move during local search


def _total(order, cost, en, tgt, ew):
    c = sum(cost[order[k]][order[k + 1]] for k in range(len(order) - 1))
    return c + ew * sum((en[t] - tgt[k]) ** 2 for k, t in enumerate(order))


def _local_search(order, cost, en, tgt, ew, check=None):
    """Hill-climb with swaps and short moves. Each candidate is scored by only the
    parts of the order it touches, so a pass costs O(n^2) instead of O(n^3)."""
    o, n = order, len(order)

    def e(k, t):
        d = en[t] - tgt[k]
        return ew * d * d

    improved = True
    while improved:
        improved = False
        if check:
            check()
        for i in range(n - 1):
            for j in range(i + 1, n):
                a, b = o[i], o[j]
                edges = {k for k in (i - 1, i, j - 1, j) if 0 <= k < n - 1}
                old = e(i, a) + e(j, b) + sum(cost[o[k]][o[k + 1]] for k in edges)
                o[i], o[j] = b, a
                new = e(i, b) + e(j, a) + sum(cost[o[k]][o[k + 1]] for k in edges)
                if new < old - 1e-9:
                    improved = True
                else:
                    o[i], o[j] = a, b
        for i in range(n):
            best_d, best_j = -1e-9, None
            for j in range(max(0, i - MOVE_WINDOW), min(n - 1, i + MOVE_WINDOW) + 1):
                if j == i:
                    continue
                lo, hi = min(i, j), max(i, j)
                seg_old = o[lo:hi + 1]
                seg_new = seg_old[:]
                seg_new.insert(j - lo, seg_new.pop(i - lo))

                def window(seg):
                    c = sum(e(lo + x, t) for x, t in enumerate(seg))
                    c += sum(cost[seg[x]][seg[x + 1]] for x in range(len(seg) - 1))
                    if lo > 0:
                        c += cost[o[lo - 1]][seg[0]]
                    if hi < n - 1:
                        c += cost[seg[-1]][o[hi + 1]]
                    return c

                d = window(seg_new) - window(seg_old)
                if d < best_d:
                    best_d, best_j = d, j
            if best_j is not None:
                o.insert(best_j, o.pop(i))
                improved = True
    return o


def _iterations(n):
    """Search effort that shrinks as sets grow, so big sets finish in seconds."""
    return max(12, min(300, int(250_000 / (n * n))))


def _optimise_idx(idxs, M, en, arc, ew, seed, check=None, progress=None):
    """Best order of the tracks at positions idxs (indexes into the matrix)."""
    n = len(idxs)
    if n <= 2:
        return list(idxs)
    tgt = _targets(n, arc)
    # start: lowest-energy track at the lowest target position, and so on
    slots = sorted(range(n), key=lambda k: tgt[k])
    ranked = sorted(idxs, key=lambda t: en[t])
    start = [0] * n
    for slot, t in zip(slots, ranked):
        start[slot] = t
    best = _local_search(start, M.cost, en, tgt, ew, check)
    best_cost = _total(best, M.cost, en, tgt, ew)
    rng = random.Random(seed)
    iters = _iterations(n)
    for it in range(iters):
        if check:
            check()
        if progress:
            progress(it, iters)
        cand = best[:]
        for _ in range(2 + n // 25):  # shake the order a little, then repair it
            a, b = rng.randrange(n), rng.randrange(n)
            cand[a], cand[b] = cand[b], cand[a]
        cand = _local_search(cand, M.cost, en, tgt, ew, check)
        c = _total(cand, M.cost, en, tgt, ew)
        if c < best_cost - 1e-9:
            best, best_cost = cand, c
    if progress:
        progress(iters, iters)
    return best


def optimise(tracks, arc, s, ew=ENERGY_WEIGHT, seed=7, check=None, progress=None):
    """Indexes into `tracks` in the best order found."""
    if len(tracks) <= 2:
        return list(range(len(tracks)))
    M = _Matrix(tracks, s)
    en = [t["energy"] for t in tracks]
    return _optimise_idx(list(range(len(tracks))), M, en, arc, ew, seed, check, progress)


def _local_search_pinned(order, free_slots, cost, en, tgt, ew, check=None):
    o, n = list(order), len(order)

    def e(k, t):
        d = en[t] - tgt[k]
        return ew * d * d

    improved = True
    while improved:
        if check:
            check()
        improved = False
        for a in range(len(free_slots) - 1):
            sa = free_slots[a]
            for b in range(a + 1, len(free_slots)):
                sb = free_slots[b]
                ta, tb = o[sa], o[sb]
                edges = {k for k in (sa - 1, sa, sb - 1, sb) if 0 <= k < n - 1}
                old_c = e(sa, ta) + e(sb, tb) + sum(cost[o[k]][o[k + 1]] for k in edges)
                o[sa], o[sb] = tb, ta
                new_c = e(sa, tb) + e(sb, ta) + sum(cost[o[k]][o[k + 1]] for k in edges)
                if new_c < old_c - 1e-9:
                    improved = True
                else:
                    o[sa], o[sb] = ta, tb
    return o


def reorder(seq, arc, s, pinned=None, check=None, progress=None):
    """Re-order tracks while keeping 0-based `pinned` indices fixed and scoring transitions into/out of them."""
    seq = list(seq)
    if len(seq) < 2:
        return seq
    assign_energy(seq)
    fixed = {i for i in (pinned or ()) if 0 <= i < len(seq)}
    if not fixed:
        return [seq[i] for i in optimise(seq, arc, s, check=check, progress=progress)]
    free_idx = [i for i in range(len(seq)) if i not in fixed]
    if len(free_idx) < 2:
        return seq
    n = len(seq)
    M = _Matrix(seq, s)
    en = [t["energy"] for t in seq]
    tgt = _targets(n, arc)

    free_slots_by_tgt = sorted(free_idx, key=lambda k: tgt[k])
    free_tracks_by_en = sorted(free_idx, key=lambda t: en[t])
    start = list(range(n))
    for slot, trk in zip(free_slots_by_tgt, free_tracks_by_en):
        start[slot] = trk

    best = _local_search_pinned(start, free_idx, M.cost, en, tgt, ENERGY_WEIGHT, check)
    best_cost = _total(best, M.cost, en, tgt, ENERGY_WEIGHT)
    rng = random.Random(7)
    iters = _iterations(len(free_idx))
    for it in range(iters):
        if check:
            check()
        if progress:
            progress(it, iters)
        cand = best[:]
        for _ in range(2 + len(free_idx) // 25):
            a, b = rng.randrange(len(free_idx)), rng.randrange(len(free_idx))
            sa, sb = free_idx[a], free_idx[b]
            cand[sa], cand[sb] = cand[sb], cand[sa]
        cand = _local_search_pinned(cand, free_idx, M.cost, en, tgt, ENERGY_WEIGHT, check)
        c = _total(cand, M.cost, en, tgt, ENERGY_WEIGHT)
        if c < best_cost - 1e-9:
            best, best_cost = cand, c
    if progress:
        progress(iters, iters)
    return [seq[i] for i in best]


def seq_cost(seq, s):
    return sum(transition_info(seq[i], seq[i + 1], s)["cost"] for i in range(len(seq) - 1))


def _ok(a, b, s):
    return not transition_info(a, b, s)["bad"]


def _pick_offender(order, bad_positions, M):
    """Of every track in a bad transition, pick the one that fits worst overall:
    fewest clean partners, then the biggest saving if it is removed."""
    involved = {order[k] for k in bad_positions} | {order[k + 1] for k in bad_positions}

    def partners(t):
        return sum(1 for o in order if o != t and (not M.bad[t][o] or not M.bad[o][t]))

    def gain(t):
        p, g = order.index(t), 0.0
        if p > 0:
            g += M.cost[order[p - 1]][t]
        if p < len(order) - 1:
            g += M.cost[t][order[p + 1]]
        if 0 < p < len(order) - 1:
            g -= M.cost[order[p - 1]][order[p + 1]]
        return g

    return min(involved, key=lambda t: (partners(t), -gain(t), t))


def auto_build(tracks, arc, s, check=None, progress=None):
    """Best order found; tracks that can't mix cleanly are set aside, not forced in.
    Returns (ordered_tracks, aside) where aside is a list of (track, reason).
    `check()` may raise to cancel; `progress(done, total)` reports the main search."""
    tracks = list(tracks)
    n = len(tracks)
    if n == 0:
        return [], []
    assign_energy(tracks)
    M = _Matrix(tracks, s)
    en = [t["energy"] for t in tracks]
    max_aside = max(1, math.ceil(n * MAX_ASIDE_FRACTION))
    order = _optimise_idx(list(range(n)), M, en, arc, ENERGY_WEIGHT, 7, check, progress)
    aside = []
    while True:
        bad = [k for k in range(len(order) - 1) if M.bad[order[k]][order[k + 1]]]
        if not bad or len(aside) >= max_aside:
            break
        t = _pick_offender(order, bad, M)
        p = order.index(t)
        if p > 0 and M.bad[order[p - 1]][t]:
            info = transition_info(tracks[order[p - 1]], tracks[t], s)
            other = tracks[order[p - 1]]
        else:
            info = transition_info(tracks[t], tracks[order[p + 1]], s)
            other = tracks[order[p + 1]]
        aside.append((tracks[t], f"doesn't mix with \"{other['name']}\": " + "; ".join(info["reasons"])))
        order.remove(t)
        if check:
            check()
        # energies are relative to the set, so refresh them, then repair the gap locally
        assign_energy([tracks[i] for i in order])
        en = [x["energy"] for x in tracks]
        order = _local_search(order, M.cost, en, _targets(len(order), arc), ENERGY_WEIGHT, check)
    return [tracks[i] for i in order], aside


def best_slot(seq, t, s):
    """Index where track t fits best in this running order."""
    return min(range(len(seq) + 1), key=lambda p: seq_cost(seq[:p] + [t] + seq[p:], s))
