"""The fixed pilot and accounting rules, no external toolchains required."""
import unittest
from trials.repair.case import NAMES, convert, dialect, module, OLD, LIMITS
from trials.repair.oracle import FIX, expected, client
from trials.repair.score import efficiency, eligible, load_sessions


class RepairTests(unittest.TestCase):
    def test_fragment(self):
        for lang in NAMES:
            cond = "x == 17 || x == 9999"
            text = dialect(lang, cond, 99)
            self.assertEqual(convert(text, lang), dialect("nova", cond, 99))
            for bad in (text+"//", text.replace("17", "012"), text.replace("17", "10000"),
                        text.replace("x", "y"), text+";", "return 99", text+"\n", ""):
                with self.assertRaises(ValueError):
                    convert(bad, lang)

    def test_fixture(self):
        self.assertEqual(len(LIMITS), 20)
        self.assertEqual(module(OLD).splitlines()[9], "return 91 / rate(x)")
        self.assertEqual(client("risk", 911).site, "10:8")
        self.assertEqual(expected(911), 0)
        self.assertEqual(expected(4095), 64)
        self.assertEqual(client("south", 84), 502)
        self.assertEqual(module(FIX).count("\n"), module(OLD).count("\n"))
        self.assertEqual(len(load_sessions()), 14)

    def test_denominator(self):
        self.assertEqual(efficiency([100, 50], [True, False]), 150)
        self.assertIsNone(efficiency([99], [False]))
        self.assertEqual(efficiency([101, 2], [True, True]), 51.5)
        with self.assertRaises(ValueError):
            efficiency([1, 2], [True])

    def test_limits(self):
        good = {"random": (1.1, 32768), "grouped": (1, 2000)}
        self.assertTrue(eligible(True, good))
        self.assertFalse(eligible(False, good))
        self.assertFalse(eligible(True, {"random": (1.0, 1)}))
        self.assertFalse(eligible(True, good | {"grouped": (1.10001, 1)}))
        self.assertFalse(eligible(True, good | {"random": (0.25, 32769)}))
