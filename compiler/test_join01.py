"""Eligibility and conservative boundaries of the isolated pass over record arrays."""

import re
import unittest
from versus_c.pipeline.measure import TASKS, source
from versus_c.pipeline.edits import edited
from versus_c.pipeline.faults import damaged
from versus_c.pipeline.proofs import typed, annotate_stock, ForceSplit
from versus_c.pipeline.join import Joined, Two


class JoinTests(unittest.TestCase):
    def compare(self, text, passes, cls=Joined):
        original = ForceSplit(text)
        normal = original.build(True)
        variant = cls(text)
        code = variant.build(True)
        self.assertEqual(original.info, variant.info)
        for k in original.done:
            if k != "run":
                self.assertEqual(original.done[k], variant.done[k])
        if passes == 3:
            self.assertEqual(variant.plans, {})
            self.assertEqual(code, normal)
        else:
            self.assertEqual(variant.plans["run"]["passes"], passes)
            self.assertEqual(variant.done["run"].count("for(;;)"), 4)
            self.assertNotEqual(code, normal)
        return variant

    def test_actual_and_changed(self):
        for task in TASKS:
            k = 2 if task == "clock" else 1
            self.compare(typed(task), k)
            self.compare(typed(task), 2, Two)
            for bad in (False, True):
                text = edited(task, bad)
                self.compare(annotate_stock(text) if task == "stock" else text, k)
        self.compare(source("stock"), 3)
        for task in ("stock", "blend"):
            self.compare(damaged(task), 2)

    def test_unrelated_names_and_scale(self):
        text = typed("stock")
        for key in (
            "Record",
            "xs",
            "ys",
            "zs",
            "rows",
            "value",
            "left",
            "right",
            "i",
            "boxes",
            "space",
        ):
            text = re.sub(r"\b" + key + r"\b", key + "Alt", text)
        c = self.compare(text.replace("4096", "511"), 1)
        self.assertIn("v_rowsAlt->len", c.done["run"])

    def test_refuse_unsuitable_projections(self):
        for before, after in (
            ("left[i]", "left[i+1]"),
            ("right[i]", "left[i]"),
            ("space(rows[i].value)", "rows[i].value"),
            ("space(rows[i].value)", "space(rows[i+1].value)"),
            ("v + 23", "v + 4294967295"),
            ("v + 23", "v - 23"),
            ("while i < rows.len", "while i < left.len"),
            ("i = i + 1", "i = i + 2"),
            ("i = 0\n    while", "i = 1\n    while"),
            ("return i", "return 0"),
            ("let v =", "let q: i32 = 2147483647 + 1\n        let v ="),
            ("let v =", "let q = boxes(ys[i])\n        let v ="),
        ):
            with self.subTest(before=before, after=after):
                text = typed("stock")
                self.assertIn(before, text)
                self.compare(text.replace(before, after), 3)

    def test_driver_visibility_only(self):
        from versus_c.pipeline.aliasing import bridge, BRIDGE, BOTH, suite

        self.assertEqual(bridge(False, False), BRIDGE)
        self.assertEqual(BOTH.count("restrict "), 2)
        for case in suite().cases.values():
            a = case.kernels
            for key, base in (
                ("plain", "c"),
                ("both", "joined"),
                ("input", "joined"),
                ("output", "joined"),
                ("proof_r", "proof"),
            ):
                left, right = a[key].generate(), a[base].generate()
                self.assertNotEqual(left, right)
                self.assertEqual(left.replace("restrict ", ""), right.replace("restrict ", ""))

    def test_share_only_in_fast_loop(self):
        from versus_c.pipeline.reuse import Reuse

        for task in TASKS:
            k = 2 if task == "clock" else 1
            c = self.compare(typed(task), k, Reuse)
            self.assertEqual(c.done["run"].count("].f_value;"), 3)
        self.compare(source("stock"), 3, Reuse)

    def test_inferred_store_requires_full_coverage(self):
        from versus_c.pipeline.auto import Auto
        from versus_c.pipeline.edits import edited

        for text in (source("stock"), edited("stock"), edited("stock", True)):
            c = self.compare(text, 1, Auto)
            self.assertEqual(c.plans["run"]["inferred"], (0, 12285))
            fast, slow = c.done["run"].split("} else {")
            for name in ("boxes", "space"):
                self.assertIn("fn_" + name + "(", slow)
                self.assertNotIn("fn_" + name + "(", fast)
            self.assertEqual(slow.count("for(;;)"), 3)
        text = source("stock")
        for before, after in (
            ("let v =", "if xs[i] > 4 { return i }\n        let v ="),
            ("rows[i] =", "rows[i+1] ="),
            ("v + 23", "v - 23"),
            ("v + 23", "v + 4294967295"),
            ("let v =", "if i > 0 { break }\n        let v ="),
            ("xs[i] % 4096", "xs[i]"),
            ("rows[i].value", "rows[i+1].value"),
        ):
            self.compare(text.replace(before, after), 3, Auto)
        extra = text.replace("value: usize", "value: usize\n    other: usize").replace(
            "value: v", "value: v, other: v"
        )
        self.compare(extra, 3, Auto)

    def test_single_pass_matches_checked_expansion(self):
        from versus_c.pipeline.once import Once, equivalent
        from versus_c.pipeline.auto import Auto

        for task in TASKS:
            for text in (source(task), typed(task), edited(task), edited(task, True)):
                equivalent(text)
        for before, after in (
            ("v + 23", "v - 23"),
            ("rows[i].value", "rows[i+1].value"),
            ("xs[i] % 4096", "xs[i]"),
            ("xs[i] % 4096", "xs[i] % 17"),
            ("rows[i] =", "rows[i+1] ="),
        ):
            text = source("stock").replace(before, after)
            equivalent(text)
            for cls in (Once, Auto):
                self.compare(text, 1 if after.endswith("% 17") else 3, cls)
