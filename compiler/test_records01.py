"""Protocol and negative controls for record-transfer studies."""

from collections import Counter
import unittest

from versus_c.records.bench import Once, Compiler
from versus_c.records.domain import (
    CALLS,
    SIZES,
    TOP,
    orders,
    reference,
    source,
    views,
    record,
    width,
)
from versus_c.records.validate import oracle, cases, scalar


class RecordTests(unittest.TestCase):
    def test_orders_respect_tail(self):
        for case in CALLS:
            for n in SIZES:
                rows = orders(case, n, 201221)
                self.assertEqual(len(rows["shuffle"]), n)
                self.assertNotEqual(rows["repeat"], rows["shuffle"])
                for order in rows.values():
                    self.assertEqual(Counter(order), Counter(rows["shuffle"]))
                    if case == "partial":
                        self.assertEqual(order[-1][-1], TOP)
                vals = rows["grouped"]
                if case == "partial":
                    vals = vals[:-1]
                keys = [record(case, row) for row in vals]
                self.assertEqual(keys, sorted(keys))

    def test_outputs_and_edits(self):
        self.assertEqual(reference("raster", [(255, 255, 255)]), [255, 31, 255])
        self.assertEqual(reference("fare", [(50, 1, 0)]), [50, 4, 54])
        self.assertEqual(reference("fare", [(50, 1, 0)], True), [50, 5, 55])
        self.assertEqual(reference("page", [(0, 126, 3)]), [129, 1, 1])
        self.assertEqual(reference("partial", [(1, 0, TOP)]), [TOP, TOP // 128, 127])
        self.assertEqual(
            reference("telemetry", [(1024, 1, 1, 2), (7, 4, 0, 1)]), [1024, 66, 28, 1, 1, 0, 4, 0]
        )
        for case in CALLS:
            self.assertEqual(reference(case, []), [])
            self.assertNotEqual(source(case), source(case, True))
            data = [(v,) * width(case) for v in range(1024)]
            before = reference(case, data)
            after = reference(case, data, True)
            self.assertEqual(before[:-2048], after[:-2048])
            self.assertNotEqual(before[-2048:-1024], after[-2048:-1024])
            self.assertEqual(before[-1024:] == after[-1024:], case == "telemetry")

    def test_coverage_before_extensions(self):
        for case in CALLS:
            for changed in (False, True):
                old, new = (cls(source(case, changed)) for cls in (Compiler, Once))
                old.build(True)
                new.build(True)
                self.assertEqual(old.info, new.info)
                active = case in ("raster", "page", "partial")
                self.assertEqual(bool(new.plans), active)
                if active:
                    self.assertEqual(
                        new.plans["run"]["inferred"], (0, 255 if case == "raster" else 16777230)
                    )
                    self.assertEqual(len(new.inlined), 2)
                else:
                    self.assertEqual(old.done, new.done)

    def test_reconstruction_intermediate(self):
        top = 2**32 - 1
        v = (top - 127) // 31
        self.assertEqual(scalar("raster", False, 0, v, top), (top // 255, ""))
        self.assertEqual(scalar("raster", False, 1, v, top), (None, "10:13"))
        self.assertEqual(scalar("raster", False, 1, v + 1, top), (None, "10:14"))

    def test_failure_order_and_complete_words(self):
        for bits in (32, 64):
            top = (1 << bits) - 1
            rows = [(0, 0, 0), (1, 0, 0)]
            got, err = oracle("raster", False, rows, (1, 2, 2, 2, 1, 0), top, top)
            self.assertEqual(err, "6:13: Nova trap: overflow")
            self.assertEqual(got[:6], [0, top, 0, top, top, top])
            got, err = oracle("page", True, rows, (1, 2, 2, 2, 2, 2), top, top)
            self.assertFalse(err)
            self.assertEqual((got[3], got[5]), views("page", (top,), True))
            for task in ("page", "fare", "raster", "telemetry"):
                self.assertTrue(any("index out of range" in c[-1] for c in cases(task, False, top)))

    def test_controls_preserve_width_and_isolate_rejections(self):
        from versus_c.records.controls import MODES, kernels, wide

        for case in CALLS:
            apps = kernels(case, False, MODES, ())
            self.assertEqual(wide(case).text, apps["c"].text.replace("uint32_t", "size_t"))
            self.assertEqual(
                apps["entry"].generate() == apps["once"].generate(), case in ("fare", "telemetry")
            )
            self.assertEqual(
                apps["word"].generate() == apps["once"].generate(), case in ("fare", "telemetry")
            )
            for key in ("entry", "word", "once"):
                self.assertEqual(apps[key].generate().count("always_inline"), 1)
