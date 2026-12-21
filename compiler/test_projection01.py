"""The isolated fused path is valid only after all of its preconditions."""

import unittest
from test_irfield01 import CLOCK, HERE, SHELF, MUTATE
from ir01 import optimize
from versus_c.integration.projectpass import generate


class Projections(unittest.TestCase):
    def test_selected(self):
        for text, count, suffix in (
            (CLOCK, 3, True),
            (SHELF, 1, True),
            *(
                (
                    (HERE / "records" / f"{key}.nova").read_text(),
                    2,
                    key in ("page", "telemetry"),
                )
                for key in ("page", "telemetry", "raster", "fare")
            ),
            ((HERE / "pipeline/stock.nova").read_text(), 2, False),
        ):
            base = optimize(text, compact=True)[0]
            c, plans = generate(text)
            self.assertEqual(len(plans), 1)
            name, plan = next(iter(plans.items()))
            self.assertEqual(len(plan["reads"]), count)
            self.assertEqual(plan["suffix"], suffix)
            self.assertTrue(c.done[name].endswith(base.done[name].split("\n", 1)[1]))
            self.assertIn("uint32_t", c.done[name])
            for k in c.done.keys() - {name}:
                self.assertEqual(c.done[k], base.done[k])

    def test_refusal(self):
        for src in (
            SHELF.replace("return q", "return p"),
            SHELF.replace("q = q + 1", "q = q + 2"),
            SHELF.replace("bins[q]", "bins[q + 1]"),
            SHELF.replace("zone(bins[q].location)", "zone(keys[q])"),
            SHELF.replace("rack * 12 + 5", "keys[p] + 1"),
            SHELF.replace("rack * 12 + 5", "keys[p] * 2 % 15"),
            SHELF.replace("rack * 12 + 5", "rack / rack % 12"),
            SHELF.replace("x / 37", "x * 1000000000"),
            SHELF.replace("x / 37", "x / (x % 3)"),
            SHELF.replace("x / 37", "x - 6"),
            SHELF.replace("x / 37", "x + 4294967296"),
            SHELF.replace(
                "return x / 37", "var tmp = Array<usize>()\n    return x / 37"
            ),
            SHELF.replace("var q:", "replace(&mut bins)\n    var q:") + MUTATE,
            CLOCK.replace("channels[n]", "ticks[n]"),
            CLOCK.replace("events[n].sequence", "events[n].original"),
            CLOCK.replace("events[n].sequence", "events[n].sequence + 4294967295"),
        ):
            with self.subTest(source=src):
                c, plans = generate(src)
                self.assertEqual(plans, {})
                self.assertEqual(
                    c.build(True), optimize(src, compact=True)[0].build(True)
                )

    def test_partial_and_full(self):
        c, plans = generate(SHELF.replace("x / 37", "x - 5"))
        self.assertFalse(plans["classify"]["suffix"])
        self.assertIn("v_keys->len == v_bins->len", c.done["classify"])
        c, plans = generate(SHELF)
        self.assertIn("v_keys->len <= v_bins->len", c.done["classify"])
        self.assertIn("v_zones->len >= v_bins->len", c.done["classify"])
