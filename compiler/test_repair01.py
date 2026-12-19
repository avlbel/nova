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

    def test_destination(self):
        from trials.repair.native import source
        from nova01 import Compiler
        from test_effects01 import trapped
        src = source("array", FIX)
        self.assertTrue(src.startswith(source("nova", FIX)))
        rc, error = trapped(Compiler(src).build(True), """
           size_t x[]={1,173}, y[]={1};
           Array_0_usize a={.data=x,.len=2}, b={.data=y,.len=1};
           fn_map_rates(&a,&b)
        """)
        self.assertEqual(rc, -6)
        self.assertEqual(error, b"9:9: Nova trap: index out of range\n")

    def test_order(self):
        from collections import Counter
        from trials.repair.measure import plan
        for loop, n, rounds in ((False, 12, 20), (True, 16, 60)):
            counts = Counter((s, o, f) for i, j, s, o, f in plan(loop))
            self.assertEqual(len(counts), n*2)
            self.assertEqual(set(counts.values()), {rounds//2})
