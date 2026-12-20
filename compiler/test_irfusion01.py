"""Preserve first failures when moving consumers before later producer operations."""

import json
from pathlib import Path
import signal
import subprocess as sp
import tempfile
import unittest

from ir01 import optimize
from test_effects01 import trapped
from test_integration01 import command, MIXED
from test_flow01 import WORK, MULTI, FLIGHTS
from test_native01 import execute

RANGE = """struct Entry { x: int[0..1] }
fn run(n: usize) -> usize {
    var buf = Array<Entry>()
    var i: usize = 0
    while i < n {
        buf.push(Entry { x: i })
        i = i + 1
    }
    var j: usize = 0
    var acc: usize = 1
    while j < buf.len {
        let v = buf[j]
        acc = acc / v.x
        j = j + 1
    }
    return acc
}
"""


class Contracts(unittest.TestCase):
    def test_range_before_consumer(self):
        for compact in (True, False):
            c, g = optimize(RANGE, compact=compact, stream=True)
            plain = optimize(RANGE, compact=compact)[0].build(True)
            for cap, n, msg in [
                (8, 3, "6:29: Nova trap: range int[0..1]"),
                (2, 3, "6:29: Nova trap: range int[0..1]"),
                (1, 3, "6:9: Nova trap: stack capacity"),
                (8, 2, "13:15: Nova trap: zero divisor"),
            ]:
                for text in (plain, c.build(True)):
                    self.assertEqual(
                        trapped(f"#define NOVA_CAP {cap}\n" + text, f"fn_run({n})"),
                        (-signal.SIGABRT, (msg + "\n").encode()),
                    )
            self.assertFalse(c.trace["run"]["fused"])
            self.assertEqual(g["run"].flow[0]["keep"], "producer trap")

    def test_nested_or_filtered(self):
        nested = (
            RANGE.replace("fn run", "struct Box { e: Entry }\nfn run")
            .replace("Array<Entry>", "Array<Box>")
            .replace("push(Entry { x: i })", "push(Box { e: Entry { x: i } })")
            .replace("v.x", "v.e.x")
        )
        for text in (
            nested,
            RANGE.replace(
                "buf.push(Entry { x: i })", "if i < n { buf.push(Entry { x: i }) }"
            ),
            RANGE.replace(
                "buf.push(Entry { x: i })",
                "let e = Entry { x: i }\n        buf.push(e)",
            ),
        ):
            c, g = optimize(text, stream=True)
            self.assertFalse(c.trace["run"]["fused"])
            self.assertEqual(
                [v.tag for v in g["run"].ops if v.op == "record" and v.risks], ["Entry"]
            )
            self.assertIn(b"range int[0..1]", trapped(c.build(True), "fn_run(3)")[1])

    def test_discharged_field_check(self):
        safe = RANGE.replace("x: i }", "x: i % 2 }").replace("acc / v.x", "acc + v.x")
        c, g = optimize(safe, stream=True)
        self.assertTrue(c.trace["run"]["fused"])
        self.assertFalse(any(v.op == "record" and v.risks for v in g["run"].ops))
        execute(c.build(True), "int main(void){return fn_run(0)!=1 || fn_run(23)!=12;}")
        direct = safe.replace("let v = buf[j]", "").replace("v.x", "buf[j].x")
        c, g = optimize(direct, stream=True)
        self.assertFalse(c.trace["run"]["fused"])
        execute(c.build(True), "int main(void){return fn_run(23)!=12;}")


class FusionCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "opt.nova"

    def report(self, src, *options):
        self.path.write_text(src)
        p = command(self.path, "--library", "--opt-ir", "--inspect", *options)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_choice(self):
        for mode in ("stream", "lookup"):
            flags = ("--ir-fusion", mode)
            info = self.report(MIXED, *flags)
            self.assertTrue(info["report"]["ir"]["fusion"]["applied"])
            self.assertFalse(info["run"]["ir"]["fusion"]["applied"])
            self.assertEqual(info["run"]["ir"]["deferred"], "compact_store")
            self.assertEqual(info["report"]["ir"]["storage_bits"], 8)
            control = self.report(MIXED, *flags, "--no-ir-pack", "--no-compact")
            self.assertNotIn("compact_store", control["run"])
            self.assertIsNone(control["report"]["ir"]["storage_bits"])
            self.assertTrue(control["report"]["ir"]["fusion"]["applied"])
            for opts in (
                [],
                ["--opt-ir", "--no-ir-eliminate"],
                ["--opt-ir", "--ir-fusion", "stream"],
            ):
                self.assertEqual(
                    command(
                        self.path, "--library", "--check", *flags, *opts
                    ).returncode,
                    2,
                )
        self.assertNotIn("fusion", self.report(MIXED)["report"]["ir"])

    def test_explanation(self):
        flags = ("--ir-fusion", "stream")
        bad = self.report(RANGE, *flags)["run"]["ir"]["fusion"]
        self.assertFalse(bad["applied"])
        self.assertEqual(
            bad["pairs"], [{"loops": ["5:5", "11:5"], "keep": "producer trap"}]
        )
        good = self.report(MULTI, *flags)["summary"]["ir"]["fusion"]
        self.assertEqual(good["mode"], "stream")
        self.assertTrue(good["applied"])
        self.assertEqual(good["pairs"][0]["reads"], 4)
        self.assertFalse(
            self.report(MULTI, "--ir-fusion", "lookup")["summary"]["ir"]["fusion"][
                "applied"
            ]
        )
        self.assertTrue(
            self.report(FLIGHTS, *flags)["report"]["ir"]["fusion"]["pairs"][0][
                "filtered"
            ]
        )
        self.assertEqual(
            self.report(WORK, *flags)["scratch"]["ir"]["fusion"]["pairs"][-1][
                "guard_count"
            ],
            2,
        )

    def test_executable(self):
        self.path.write_text(
            MULTI
            + """
fn main() -> i32 {
    var events = Array<usize>()
    events.push(300)
    events.push(100)
    if summary(&events) == 1720 { return 0 }
    return 1
}
"""
        )
        exe = self.path.with_suffix(".bin")
        for mode in ("lookup", "stream"):
            p = command(self.path, "--opt-ir", "--ir-fusion", mode, "-o", exe)
            self.assertEqual(p.returncode, 0, p.stderr)
            sp.run([exe], check=True, timeout=5)
