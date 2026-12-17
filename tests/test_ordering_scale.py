import random, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import mk
from jogwheel.core import ordering

S = ordering.Settings(4.0, 0.5)


def big_set(n, seed=3):
    rng = random.Random(seed)
    return [mk(f"t{i}", f"{rng.randint(1, 12)}{rng.choice('AB')}", rng.randint(68, 112), rng.random())
            for i in range(n)]


class Scale(unittest.TestCase):
    def test_a_99_track_set_finishes_quickly(self):
        """This used to take many minutes, with no feedback. Generous limit for slow CI machines."""
        tr = big_set(99)
        t0 = time.time()
        seq, aside = ordering.auto_build(tr, "up", S)
        self.assertLess(time.time() - t0, 30)
        self.assertEqual(sorted(t["name"] for t in seq + [a for a, _ in aside]), sorted(t["name"] for t in tr))
        self.assertLessEqual(len(aside), 30)

    def test_energy_arc_is_followed_on_a_big_set(self):
        seq, _ = ordering.auto_build(big_set(60), "up", ordering.Settings(6.0, 0.0))
        third = len(seq) // 3
        low = sum(t["energy"] for t in seq[:third]) / third
        high = sum(t["energy"] for t in seq[-third:]) / third
        self.assertLess(low + 0.3, high)

    def test_cancel_stops_the_search(self):
        calls = []

        class Stop(Exception):
            pass

        def check():
            calls.append(1)
            if len(calls) > 3:
                raise Stop()
        with self.assertRaises(Stop):
            ordering.auto_build(big_set(40), "up", S, check=check)

    def test_progress_is_reported_and_completes(self):
        seen = []
        ordering.auto_build(big_set(30), "down", S, progress=lambda d, t: seen.append((d, t)))
        self.assertTrue(seen)
        self.assertEqual(seen[-1][0], seen[-1][1])
        self.assertEqual([d for d, _ in seen], sorted(d for d, _ in seen))

    def test_tiny_sets_still_work(self):
        self.assertEqual(ordering.auto_build([], "up", S), ([], []))
        one = [mk("a", "8A", 90, 1)]
        self.assertEqual(ordering.auto_build(one, "up", S)[0], one)


if __name__ == "__main__":
    unittest.main()
