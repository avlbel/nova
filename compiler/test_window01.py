"""Audit allocation and accounting independently of the participant responses."""
import unittest
from trials.window import play, score, oracle


class WindowTests(unittest.TestCase):
    def test_blind_packets(self):
        for i in range(3):
            modes = {m for m, block in play.CELLS.values() if block == i}
            self.assertEqual(modes, {"read", "all", "short", "full"})
            start = {play.handle([], m, i, ["start"], None) for m in modes}
            self.assertEqual(len(start), 1)
            self.assertEqual(set(play.order(i)), set(play.TASKS))

    def test_limits(self):
        for mode in ("read", "short", "full"):
            self.assertGreaterEqual(play.left(mode, 0), 0)
            with self.assertRaises(ValueError):
                play.read(mode, 0, list(play.TASKS))
            for bad in (["ash", "ash"], ["absent"], []):
                with self.assertRaises(ValueError):
                    play.read(mode, 0, bad)
        with self.assertRaises(ValueError):
            play.read("all", 0, ["ash"])

    def test_defer_and_invalid(self):
        for bad in (set(), {0}):
            self.assertEqual(score.grade(bad, -3), (False, False))
        for x in (False, 1.0, -4, 4096):
            with self.assertRaises(ValueError):
                play.handle([{"ok": True, "args": ["start"]}], "read", 0, ["first"],
                            dict.fromkeys(play.TASKS, x))

    def test_automatic_is_conservative(self):
        bad = oracle.violations()
        for mode in ("short", "full"):
            for name in play.TASKS:
                result = score.automatic(mode, name)
                if result != -3:
                    self.assertTrue(score.grade(bad[name], result)[1], (mode, name, result))
