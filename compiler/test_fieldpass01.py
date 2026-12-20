"""Induction proof, order-independent field binding and intentional refusals."""

import unittest
from versus_c.records.bench import Once, source, CALLS
from versus_c.records.fieldpass import Carry, Reload
from versus_c.pipeline.measure import source as earlier


class FieldPassTests(unittest.TestCase):
    def compare(self, text, applies=False):
        old = Once(text)
        normal = old.build(True)
        for cls in (Carry, Reload):
            new = cls(text)
            code = new.build(True)
            self.assertEqual(new.info, old.info)
            self.assertEqual(new.done.keys(), old.done.keys())
            self.assertTrue(all(new.done[k] == old.done[k] for k in old.done if k != "run"))
            self.assertEqual(code != normal, applies)
            if applies:
                self.assertEqual(len(new.inlined), 2)
                self.assertIn(old.done["run"].split("{\n", 1)[1], new.done["run"])
                self.assertEqual(new.plans["run"]["passes"], 1)
                self.assertEqual(new.plans["run"]["carry"], cls is Carry)
            else:
                self.assertEqual(new.plans, old.plans)
        return new

    def test_existing_paths(self):
        for case in CALLS:
            for changed in (False, True):
                self.compare(source(case, changed), case in ("fare", "telemetry"))
        for case in ("clock", "blend", "stock"):
            self.compare(earlier(case))

    def test_bind_by_field(self):
        text = source("telemetry")
        for before, after in (
            ("line: channel, amplitude: power", "amplitude: power, line: channel"),
            ("amplitude: usize\n    line: usize", "line: usize\n    amplitude: usize"),
            ("    i = 0\n    while", "    i = 0\n    while"),
        ):
            c = self.compare(text.replace(before, after), True)
            self.assertEqual([u.interval for u, _ in c.inlined], [(0, 4095 * 255), (0, 4095)])
        swapped = text.replace("band(rows[i].amplitude)", "band(rows[i].line)").replace(
            "rack(rows[i].line)", "rack(rows[i].amplitude)"
        )
        c = self.compare(swapped, True)
        self.assertEqual([u.interval for u, _ in c.inlined], [(0, 4095), (0, 4095 * 255)])

    def test_distinct_bindings(self):
        text = source("fare").replace("units", "j").replace("price", "k")
        self.compare(text, True)
        for a, b in (
            ("var j: usize = 0", "var j: usize = 1"),
            ("j = j + 1", "j = j + 2"),
            ("while j < rows.len", "while j < xs.len"),
            ("fee(rows[j].amount)", "fee(rows[j].amount + j)"),
            ("right[k]", "right[k+1]"),
            ("right[k]", "left[k]"),
            ("return k", "return j"),
            ("rows[i] =", "if units == 0 { return i }\n        rows[i] ="),
            ("let extra =", "let q = fee(ys[i])\n        let extra ="),
            ("v * 7", "v - 7"),
            ("v * 7", "v * 4294967295"),
            ("xs[i] % 4096", "xs[i]"),
            ("units * price", "units * i"),
        ):
            with self.subTest(a=a, b=b):
                original = source("fare")
                self.assertIn(a, original)
                self.compare(original.replace(a, b))

    def test_unsafe_field_order(self):
        for a, b in (
            ("amplitude: power", "amplitude: power / channel"),
            ("amplitude: power", "amplitude: power - channel"),
            ("amplitude: power", "amplitude: band(power)"),
            ("line: channel", "line: ws[i+1]"),
            ("v / 16", "v / (v % 63)"),
        ):
            with self.subTest(a=a, b=b):
                text = source("telemetry")
                self.assertIn(a, text)
                self.compare(text.replace(a, b))

    def test_false_edits_keep_only_first_output(self):
        from versus_c.records.neighbors import comparison, mistake
        from versus_c.records.domain import TASKS, width

        for task in TASKS:
            rows, old, good, bad = comparison(task)
            n = len(rows)
            self.assertEqual(len(bad), width(task) * n)
            self.assertEqual(good[:-n], bad[:-n])
            self.assertNotEqual(good[-n:], bad[-n:])
            self.assertEqual(old[-n:] == good[-n:], task == "telemetry")
            self.compare(mistake(task), task in ("fare", "telemetry"))
