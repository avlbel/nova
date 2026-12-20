"""An untouched suffix can contain values outside the supplier interval."""

import unittest
from versus_c.records.bench import source, CALLS
from versus_c.records.fieldpass import Carry
from versus_c.records.prefixpass import Prefix, Forward, total_word


class PrefixTests(unittest.TestCase):
    def compare(self, text, applies):
        c = Prefix(text)
        old = Carry(text)
        code = c.build(True)
        before = old.build(True)
        self.assertEqual(c.info, old.info)
        self.assertEqual(c.inlined, old.inlined)
        self.assertEqual(c.done.keys(), old.done.keys())
        for fn in c.done.keys() - {"run"}:
            self.assertEqual(c.done[fn], old.done[fn])
        self.assertEqual(code != before, applies)
        self.assertEqual(c.plans.get("run", {}).get("suffix", False), applies)
        if applies:
            self.assertEqual(code.split("} else {")[-1], before.split("} else {")[-1])
            self.assertEqual(code.count("= fn_page("), before.count("= fn_page(") + 1)
            self.assertEqual(
                code.count("= fn_offset("), before.count("= fn_offset(") + 1
            )
        else:
            self.assertEqual(c.plans, old.plans)
        return c

    def test_full_word_reuse(self):
        for changed in (False, True):
            text = source("page", changed)
            a, b = Prefix(text), Forward(text)
            first, second = a.build(True), b.build(True)
            self.assertEqual(a.info, b.info)
            self.assertEqual(a.plans, b.plans)
            self.assertEqual(first.split("} else {")[-1], second.split("} else {")[-1])
            self.assertEqual(first.split("for(;;){")[1], second.split("for(;;){")[1])
            wide = second.split("for(;;){")[2].split("} else {")[0]
            self.assertEqual(wide.count("].f_address"), 1)
            self.assertIn("= fn_page(", wide)
            self.assertIn("= fn_offset(", wide)
            self.assertNotIn("uint32_t", wide)
            self.assertNotIn("call_arg", wide)
            for task in ("raster", "fare", "telemetry"):
                src = source(task, changed)
                self.assertEqual(Prefix(src).build(True), Forward(src).build(True))

    def test_domain(self):
        for task in CALLS:
            for changed in (False, True):
                self.compare(source(task, changed), task in ("page", "partial"))

    def test_counters_and_projections(self):
        text = (
            source("page")
            .replace("address", "value")
            .replace("rows", "data")
            .replace("xs", "blocks")
        )
        c = self.compare(text, True)
        guard = c.plans["run"]["guard"]
        self.assertIn("v_blocks->len <= v_data->len", guard)
        self.assertIn("v_left->len == v_data->len", guard)
        self.assertIn("v_zs->len >= v_blocks->len", guard)
        self.compare(text.replace("v / 128", "(v % 256 + 1) / 2"), True)
        for a, b in (
            ("i = i + 1", "i = i + 2"),
            ("right[i]", "right[i + 1]"),
            ("i = 0\n    while", "i = 1\n    while"),
            ("let delta", "if block == 0 { return i }\n        let delta"),
            ("v / 128", "(v + 1) / 128"),
            ("v % 128", "(v * 2) % 128"),
            ("v / 128", "128 / (v % 2)"),
        ):
            with self.subTest(a=a, b=b):
                self.assertIn(a, text)
                self.compare(text.replace(a, b), False)

    def test_word_safety(self):
        for expr, ok in (
            ("v", True),
            ("v + 0", True),
            ("v + 1", False),
            ("0 - v", False),
            ("v / (v % 5)", False),
            ("v % (v % 3 + 1)", True),
            ("v / 2 * 2", True),
            ("v / 2 * 2 + 2", False),
            ("(v / 65536) * 65536 + 65535", True),
            ("(v / 65536) * 65536 + 65536", False),
            ("v % 4294967296", False),
            ("v / 4294967295 * 4294967295", True),
        ):
            with self.subTest(expr=expr):
                c = Carry("fn check_word(v: usize) -> usize { return " + expr + " }")
                self.assertEqual(total_word(c.fns["check_word"]), ok)


class DynamicInputs(unittest.TestCase):
    def test_existing_records(self):
        from versus_c.records.extent import batch

        top = 2**64 - 1
        self.assertEqual(batch([], 0, False), ([], []))
        rows = [(top, 258, 16), (2, 3, top), (3, 4, 0)]
        for changed, divisor in ((False, 128), (True, 192)):
            for used in range(4):
                inputs, outputs = batch(rows, used, changed)
                self.assertEqual(inputs[0] >> 16, used)
                self.assertEqual(inputs[0] & 65535, 65535)
                computed = [65535 * 256 + 2, 530, 772]
                expected = computed[:used] + [16, top, 0][used:]
                self.assertEqual(
                    outputs,
                    expected
                    + [v // divisor for v in expected]
                    + [v % divisor for v in expected],
                )
