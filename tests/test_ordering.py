import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import mk
from jogwheel.core import ordering
from jogwheel.core.keys import camelot_to_name, key_cost, parse_key

S = ordering.Settings()


class Keys(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_key("8A"), "8A")
        self.assertEqual(parse_key("Am"), "8A")
        self.assertEqual(parse_key("C"), "8B")
        self.assertEqual(parse_key("F# minor"), "11A")
        self.assertEqual(parse_key("Bb"), "6B")
        self.assertIsNone(parse_key("nonsense"))

    def test_roundtrip(self):
        for n in range(1, 13):
            for l in "AB":
                self.assertEqual(parse_key(camelot_to_name(f"{n}{l}")), f"{n}{l}")

    def test_cost(self):
        self.assertEqual(key_cost("8A", "8A")[0], 0)
        self.assertLess(key_cost("8A", "9A")[0], key_cost("8A", "11A")[0])
        self.assertEqual(key_cost("8A", "3B")[1], "CLASH")


class Ordering(unittest.TestCase):
    def test_half_double_time_is_a_match(self):
        self.assertAlmostEqual(ordering.bpm_cost(90, 180, S)[1], 0)

    def test_tempo_limit_flags(self):
        info = ordering.transition_info(mk("a", "8A", 100, 1), mk("b", "8A", 120, 1), S)
        self.assertTrue(info["bad"])

    def test_energy_arc_up(self):
        tr = [mk(str(i), "8A", 120, e) for i, e in enumerate([5, 1, 9, 3, 7])]
        seq, aside = ordering.auto_build(tr, "up", S)
        energies = [t["energy"] for t in seq]
        self.assertEqual(energies, sorted(energies))
        self.assertEqual(aside, [])

    def test_two_track_clash_is_checked(self):
        tr = [
            mk("a", "8A", 120, 1),
            mk("b", "3B", 120, 2)
        ]
        seq, aside = ordering.auto_build(tr, "up", S)

        self.assertEqual(len(aside), 1)
        self.assertEqual(len(seq), 1)
        self.assertFalse(
            any(
                ordering.transition_info(seq[i], seq[i + 1], S)["bad"]
                for i in range(len(seq) - 1)
            )
        )

    def test_clashing_track_is_set_aside(self):
        tr = [mk("a", "8A", 120, 1), mk("b", "9A", 121, 2), mk("c", "10A", 122, 3),
              mk("d", "11A", 122, 4), mk("odd", "3B", 90, 5), mk("e", "12A", 123, 6)]
        seq, aside = ordering.auto_build(tr, "up", S)
        self.assertIn("odd", [t["name"] for t, _ in aside])
        self.assertNotIn("odd", [t["name"] for t in seq])

    def test_aside_is_capped(self):
        tr = [mk(str(i), f"{(i * 5) % 12 + 1}A", 80 + i * 12, i) for i in range(10)]
        _, aside = ordering.auto_build(tr, "up", S)
        self.assertLessEqual(len(aside), 3)

    def test_best_slot_and_auto_settings(self):
        seq = [mk("a", "8A", 120, 1), mk("c", "10A", 120, 3)]
        self.assertEqual(ordering.best_slot(seq, mk("b", "9A", 120, 2), S), 1)
        s, _ = ordering.auto_settings([mk("x", "8A", 90, 1), mk("y", "8A", 95, 2)])
        self.assertEqual(s.max_shift, 4.0)


if __name__ == "__main__":
    unittest.main()
