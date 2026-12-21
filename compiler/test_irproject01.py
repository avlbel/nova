"""An opt-in IR transform. Check the CLI, refusal and coexistence of passes."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ir01 import IR, optimize
from test_integration01 import BIND, command
from test_ircount01 import TALLY
from test_irfield01 import CLOCK, MUTATE, SHELF, HERE
from test_irreduce01 import SENSOR
from test_native01 import execute
from versus_c.integration.capturepass import generate

ARGS = ("--opt-ir", "--ir-fusion", "project")


class IRProject(unittest.TestCase):
    def test_identical(self):
        for text in (
            SHELF,
            CLOCK,
            SHELF.replace("x / 37", "x - 5"),
            SHELF.replace("keys", "a").replace("bins", "longv_a"),
            *(
                (HERE / "records" / f"{k}.nova").read_text()
                for k in ("fare", "page", "telemetry", "raster")
            ),
        ):
            ref, plans = generate(text)
            c, graphs = optimize(text, compact=True, project=True)
            self.assertEqual(ref.build(True), c.build(True))
            self.assertEqual(c.info, ref.info)
            self.assertEqual([k for k in c.done if c.trace[k]["fused"]], list(plans))
            for key, plan in plans.items():
                reads = c.trace[key]["projection"]["reads"]
                for old, read in zip(plan["reads"], reads, strict=True):
                    self.assertEqual(old, {k: read[k] for k in old})
                    self.assertTrue(read["counter"] and read["output"])
                self.assertEqual(
                    len([v for v in graphs[key].ops if v.op == "while"]), len(reads) + 1
                )

    def test_decline(self):
        call = """
fn disturb(xs: &mut Array<Bin>) -> usize {
    xs[0] = Bin { location: 65536 }
    return 3
}
"""
        for src in (
            SHELF.replace("var q:", "replace(&mut bins)\n    var q:") + MUTATE,
            SHELF.replace("q = q + 1", "replace(&mut bins)\n        q = q + 1")
            + MUTATE,
            SHELF.replace(
                "zone(bins[q].location)", "bins[q].location + disturb(&mut bins)"
            )
            + call,
            SHELF.replace("q = q + 1", "q = q + 2"),
            SHELF.replace("var q: usize = 0", "var q: usize = 1"),
            SHELF.replace("bins[p] =", "bins[0] ="),
            SHELF.replace("bins[q]", "bins[p]"),
            SHELF.replace("return q", "return p"),
            SHELF.replace("x / 37", "x * 1000000000"),
            SHELF.replace("x / 37", "x - 6"),
            SHELF.replace("x / 37", "x / (x % 3)"),
            SHELF.replace("rack * 12 + 5", "(keys[p] + 1) % 2048"),
            SHELF.replace("location: usize", "location: int[0..100]"),
            SHELF.replace("let rack =", "let rack: int[0..100] ="),
            SHELF.replace("x: usize", "x: int[0..500]"),
            SHELF.replace(
                "return x / 37", "var tmp = Array<usize>()\n    return x / 37"
            ),
            CLOCK.replace("channels[n]", "ticks[n]"),
            CLOCK.replace("events[n].sequence", "events[n].original"),
        ):
            with self.subTest(src=src):
                before = optimize(src)[0]
                after = optimize(src, project=True)[0]
                self.assertFalse(any(t["fused"] for t in after.trace.values()))
                self.assertEqual(before.build(True), after.build(True))

    def test_coexist(self):
        text = SHELF + BIND + TALLY + SENSOR
        opts = dict(prove_sum=True, prove_count=True, compact=True)
        for pack in (True, False):
            with patch("ir01.IR", wraps=IR) as build:
                c, graphs = optimize(text, project=True, pack=pack, **opts)
                self.assertEqual(build.call_count, len(graphs))
            base = optimize(text, pack=pack, **opts)[0]
            self.assertTrue(c.trace["classify"]["fused"])
            self.assertEqual(c.trace["run"]["deferred"], "compact_store")
            for key in ("run", "tally", "calibrate", "zone"):
                self.assertEqual(c.done[key], base.done[key])
                self.assertFalse(c.trace[key]["fused"])
            self.assertEqual(
                c.trace["tally"]["count_sites"], base.trace["tally"]["count_sites"]
            )
            self.assertEqual(
                c.trace["calibrate"]["sum_bounds"],
                base.trace["calibrate"]["sum_bounds"],
            )

    def test_cli(self):
        path = HERE / "integration/shelf.nova"
        out = command(path, "--library", "--inspect", *ARGS)
        self.assertEqual(out.returncode, 0, out.stderr)
        info = json.loads(out.stdout)
        self.assertFalse(info["zone"]["ir"]["fusion"]["applied"])
        plan = info["classify"]["ir"]["fusion"]
        self.assertEqual(plan["mode"], "project")
        self.assertTrue(plan["applied"] and plan["suffix"])
        self.assertEqual(plan["store"], "13:9")
        self.assertEqual(
            plan["lengths"], [["keys", "<=", "bins"], ["zones", ">=", "bins"]]
        )
        self.assertEqual(
            plan["reads"],
            [
                dict(
                    site="18:25",
                    field="location",
                    interval=[5, 24569],
                    counter="q",
                    output="zones",
                )
            ],
        )
        self.assertEqual(
            command(path, "--library", "--emit-c", *ARGS).stdout,
            generate(SHELF)[0].build(True),
        )
        for bad in (
            ARGS[1:],
            (*ARGS, "--ir-fusion", "stream"),
            (*ARGS, "--ir-reserve", "view"),
            (*ARGS, "--ir-split"),
            (*ARGS, "--no-ir-eliminate"),
        ):
            self.assertEqual(command(path, "--library", "--check", *bad).returncode, 2)
        for kw in (
            dict(stream=True),
            dict(fuse_lookup=True),
            dict(eliminate=False),
            dict(reserve="plain"),
            dict(split_frame=True),
        ):
            with self.assertRaises(ValueError):
                optimize(SHELF, project=True, **kw)

    def test_program(self):
        main = """
fn main() -> i32 {
    var keys = Array<usize>()
    var bins = Array<Bin>()
    var out = Array<usize>()
    keys.push(2047)
    bins.push(Bin { location: 0 })
    bins.push(Bin { location: 370000 })
    out.push(0)
    out.push(0)
    let n = classify(&keys, &mut bins, &mut out)
    if n == 2 && out[0] == 664 && out[1] == 10000 { return 0 }
    return 1
}
"""
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "test.nova"
            path.write_text(SHELF + main)
            p = command(path, "--emit-c", *ARGS)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("nova_rows", p.stdout)
            execute(p.stdout, "")
