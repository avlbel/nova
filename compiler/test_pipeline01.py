"""Record pipeline controls independent of the platform-specific timing archive."""

from collections import Counter
import unittest

from versus_c.pipeline.inputs import TASKS, TOP, expected, orders, outputs
from versus_c.pipeline.measure import COMPILERS, source, kernels
from versus_c.pipeline.price import audit
from versus_c.pipeline.report import part, ratios
from versus_c.pipeline.stages import program
from versus_c.pipeline.validate import series


class PipelineTests(unittest.TestCase):
    def test_orders(self):
        for task in TASKS:
            data = orders(task)
            counts = Counter(data["repeat"])
            self.assertEqual(len(counts), 1024)
            self.assertEqual(set(counts.values()), {8})
            for values in data.values():
                self.assertEqual(Counter(values), counts)
            self.assertNotEqual(data["repeat"], data["distinct"])
            keys = [expected(task, r)[0] for r in data["grouped"]]
            self.assertEqual(keys, sorted(keys))

    def test_bad_clock_stops_before_consumers(self):
        data = [(0, 0, 0), (23, 59, 59), (24, 0, 60), (0, 60, 0)]
        self.assertEqual(
            outputs("clock", data), [0, 86399, TOP, TOP] + [TOP] * 4 + [2, TOP, TOP, TOP]
        )
        self.assertEqual(outputs("clock", data[:2]), [0, 86399, 0, 95, 0, 2359])
        self.assertEqual(outputs("clock", []), [])
        for stage in ("left", "right", "supply"):
            self.assertEqual(outputs("clock", data, stage), outputs("clock", data))

    def test_rounding_and_boundaries(self):
        self.assertEqual(expected("blend", (65535, 0, 15)), (4095, 16, 6))
        self.assertEqual(expected("blend", (TOP, TOP, TOP)), (65535, 255, 100))
        self.assertEqual(expected("stock", (TOP, TOP, TOP)), (12285, 512, 3))
        self.assertEqual(expected("stock", (8, 8, 8)), (24, 1, 0))
        self.assertEqual(outputs("stock", [(23, 0, 0)], "left"), [23, 1, TOP])
        self.assertEqual(outputs("stock", [(23, 0, 0)], "right"), [23, TOP, 1])
        self.assertEqual(outputs("stock", [(23, 0, 0)], "supply"), [23, TOP, TOP])

    def test_coverage(self):
        proofs = list(audit())
        for task in TASKS:
            entries = {p["mode"]: p for p in proofs if p["task"] == task}
            self.assertEqual(set(entries), set(COMPILERS))
            n = 0 if task == "stock" else 2
            self.assertEqual(len(entries["narrow"]["inlined"]), n)
            self.assertEqual(entries["narrow"]["calls"], 2 - n)
            self.assertEqual(len(entries["project"]["uses"]), n)
            self.assertEqual(program(task, "both"), source(task))
            self.assertNotIn("left[i]", program(task, "right"))
            self.assertNotIn("right[i]", program(task, "left"))
        variants = kernels("stock")
        self.assertEqual(len({variants[k].generate() for k in COMPILERS}), 1)

    def test_first_failure_precedence(self):
        for bits in (32, 64):
            tests = list(series("clock", 2**bits - 1))
            self.assertTrue(
                any(
                    caps == (0, 0, 0)
                    and len(rows) > 0
                    and not error
                    and writes.get(3 * len(rows)) == 0
                    for mode, rows, caps, writes, error in tests
                    if mode == "P"
                )
            )
            self.assertTrue(
                any(
                    error.startswith("27:9:") and caps[1] == caps[2] == 0
                    for _, _, caps, _, error in tests
                )
            )
        self.assertEqual(ratios([(10, 11, 0), (20, 22, 1)]), [1.1] * 5)
        self.assertEqual(
            [len(x) for x in part([(1, 2, i % 2) for i in range(40)])], [40, 20, 20, 20, 20]
        )

    def test_inlining_preserves_entry(self):
        from versus_c.pipeline.entry import annotate, ForceNarrow, PreventNarrow, NarrowCompiler

        for task in TASKS:
            text = source(task)
            plain = NarrowCompiler(text)
            code = plain.build(True)
            for cls in (ForceNarrow, PreventNarrow):
                c = cls(text)
                self.assertEqual(c.build(True), annotate(code, plain.done["run"], cls.policy))
                self.assertEqual(c.info, plain.info)
                self.assertEqual(c.done, plain.done)
        with self.assertRaises(ValueError):
            annotate("xx", "x", "force")

    def test_neighbor_changes_hidden_from_first_output(self):
        from versus_c.pipeline.edits import edited, reference, revised
        from versus_c.pipeline.manual import manual

        for task, row in [
            ("clock", (0, 15, 0)),
            ("blend", (65535, 65535, 0)),
            ("stock", (1, 0, 0)),
        ]:
            self.assertNotEqual(reference(task), manual(task))
            self.assertNotEqual(source(task), edited(task))
            good = revised(task, [row])
            bad = revised(task, [row], True)
            self.assertEqual(good[:2], bad[:2])
            self.assertNotEqual(good[2], bad[2])
        self.assertEqual(revised("clock", [(24, 60, 60)]), [TOP, TOP, 0])
