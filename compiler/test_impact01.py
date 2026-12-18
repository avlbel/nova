"""Cross-revision review is a separate experiment, outside the compiler CLI."""
import unittest

from impact.compare import compare, snapshot
from impact.samples import examples


class Impact(unittest.TestCase):
    def pair(self, key):
        return compare(*(snapshot(s) for s in examples()[key]))

    def test_silent_regression(self):
        diff = self.pair("tariff")
        self.assertEqual(diff["facts"], {})
        self.assertEqual(diff["edited"], ["rate"])
        self.assertEqual(diff["review"]["quote"], ["rate", "invoice", "quote"])
        self.assertIn("refund", diff["review"])
        self.assertNotIn("stable", diff["review"])
        self.assertNotIn("refund", self.pair("invoice")["review"])

    def test_no_fake_edges(self):
        self.assertEqual(self.pair("comment")["review"], {})
        old = "fn f() -> usize { return 1 }\nfn g() -> usize { let f: usize = 2\nreturn f }"
        self.assertEqual(compare(snapshot(old), snapshot(old.replace("return 1", "return 3")))["review"],
                         {"f": ["f"]})

    def test_fail_closed(self):
        for key in ("unknown", "borrow", "escape", "syntax"):
            diff = self.pair(key)
            self.assertEqual(diff["status"], "unknown")
            self.assertIsNone(diff["facts"])
            self.assertIsNone(diff["review"])
            self.assertIsNone(diff["errors"]["before"])
            self.assertIsNotNone(diff["errors"]["after"])

    def test_added_and_removed(self):
        a = snapshot("fn f() -> usize { return 1 }")
        b = snapshot("fn g() -> usize { return 1 }")
        self.assertEqual(compare(a, b)["edited"], ["f", "g"])
        self.assertEqual(compare(b, a)["facts"]["g"]["event"], "removed")

    def test_record_change(self):
        s = "struct Data { n: usize }\nfn f() -> usize { return 1 }"
        diff = compare(snapshot(s), snapshot(s.replace('usize }', 'i32 }', 1)))
        self.assertTrue(diff["types_changed"])
        self.assertIn("f", diff["review"])

    def test_native(self):
        from impact.probes import observe
        for key, pair in examples().items():
            if key in ("unknown", "borrow", "escape", "syntax"):
                continue
            for side, text in enumerate(pair):
                with self.subTest(key=key, side=side):
                    rows = list(observe(key, text, side))
                    if key == "capacity":
                        list(observe(key, text, side, cap=1))
                    if key == "layout":
                        regular = list(observe(key, text, side, compact=False))
                        self.assertEqual(rows[:-2], regular[:-2])
                        self.assertEqual(int(rows[-2][-1]), 12 if side else 4)
                        self.assertEqual(int(regular[-2][-1]), 12)

    def test_failure_on_either_side(self):
        old, bad = map(snapshot, examples()["unknown"])
        self.assertNotIn("info", bad)
        self.assertEqual(compare(bad, old)["status"], "unknown")
        self.assertEqual(bad["error"]["code"], "E_UNKNOWN")
        self.assertIn("effects: unknown", bad["error"]["message"])

    def test_schema_signals(self):
        for name, field in (("read", "reads"), ("origin", "returns_ref_from"),
                            ("write", "writes"), ("overflow", "may_trap")):
            diff = self.pair(name)
            for fn in ("leaf", "relay", "top"):
                self.assertIn(field, diff["facts"][fn])
        for name in ("capacity", "priority"):
            self.assertEqual(self.pair(name)["facts"], {})
