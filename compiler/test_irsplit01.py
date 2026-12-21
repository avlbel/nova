"""An empty first lane is a runtime guard, not a proof of availability."""

import json
import subprocess as sp
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import flow01
from ir01 import optimize
from test_integration01 import BIND, command
from test_irreduce01 import SENSOR
from test_ircount01 import FILTER
from versus_c.integration.frame_split import split

FLAGS = ("--opt-ir", "--ir-fusion", "stream", "--ir-split")
OPTS = dict(prove_sum=True, prove_count=True, stream=True, compact=True)


def emit(text, **kw):
    comp, _ = optimize(text, **{**OPTS, **kw})
    return comp.build(True), comp.trace


class SplitPass(unittest.TestCase):
    def test_select(self):
        for pack in (True, False):
            with patch.object(flow01, "plan", wraps=flow01.plan) as select:
                code, trace = emit(SENSOR, split_frame=True, pack=pack)
            self.assertEqual(select.call_count, 1)
            self.assertEqual(
                trace["calibrate"]["split"],
                {"applied": True, "site": "2:5", "fallback": "stream"},
            )
            original, _ = split(SENSOR, pack=pack)
            self.assertEqual(
                code.replace(PORTABLE, "static __attribute__((noinline)) "), original
            )
            hot = code.split("size_t fn_calibrate(")[1]
            self.assertNotIn("v_values", hot)
            self.assertNotIn("leave_frame(", hot)
            self.assertIn("return nova_slow_calibrate(v_samples);", hot)
            self.assertIn("SIZE_MAX / UINT64_C(3031)", hot)

    def test_refusal(self):
        for text in (
            BIND,
            FILTER,
            SENSOR.replace("return total + alerts", "return values.len"),
            SENSOR.replace(
                "return total + alerts",
                "if alerts > 0 { return total }\n    return alerts",
            ),
            SENSOR.replace(
                "var values =", "var extra = Array<i32>()\n    var values ="
            ),
            "fn echo(a: usize) -> usize { return a }\n"
            + SENSOR.replace("return total + alerts", "return echo(total)"),
            SENSOR.replace("var values =", "var start: usize = 0\n    var values ="),
            SENSOR.replace(
                "values.push(3 * reading + 7)", "values.push(samples[i] / i)"
            ),
            SENSOR.replace(
                "values.push(3 * reading + 7)", "if i > 0 { values.push(reading) }"
            ),
            SENSOR.replace(
                "values.push(3 * reading + 7)", "values.push(samples[i] + i)"
            ),
        ):
            with self.subTest(text=text):
                before, trace = emit(text)
                after, result = emit(text, split_frame=True)
                self.assertEqual(before, after)
                for k, item in result.items():
                    info = item.pop("split")
                    self.assertFalse(info["applied"])
                    self.assertTrue(info["keep"])
                    self.assertEqual(trace[k], item)

    def test_program_without_parameters(self):
        # The second call enters a ready lane. A separate local initializer
        # and a strict bound exercise the no-argument fallback signature.
        source = (
            SENSOR.replace("samples: &Array<usize>", "")
            .replace("samples.len", "8")
            .replace("samples[i]", "i")
        )
        source += """
fn main() -> i32 {
    if calibrate() != 140 { return 1 }
    if calibrate() != 140 { return 2 }
    return 0
}
"""
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "task.nova"
            exe = Path(work) / "run"
            path.write_text(source)
            r = command(path, "--inspect", *FLAGS)
            self.assertEqual(r.returncode, 0, r.stderr)
            info = json.loads(r.stdout)
            self.assertTrue(info["calibrate"]["ir"]["split"]["applied"])
            self.assertFalse(info["main"]["ir"]["split"]["applied"])
            for args in ((), FLAGS):
                r = command(path, "-o", exe, *args)
                self.assertEqual(r.returncode, 0, r.stderr)
                sp.run([exe], check=True, timeout=10)

    def test_require_stream(self):
        for opts in (
            {},
            {"stream": True, "eliminate": False},
            {"stream": True, "fuse_lookup": True},
        ):
            with self.assertRaisesRegex(ValueError, "stream"):
                optimize(SENSOR, split_frame=True, **opts)

    def test_public_interface(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "t.nova"
            path.write_text(SENSOR)
            for args in (
                (),
                ("--opt-ir",),
                ("--opt-ir", "--ir-fusion", "lookup"),
                (*FLAGS[:-1], "--no-ir-eliminate"),
                (*FLAGS[:-1], "--ir-reserve", "view"),
            ):
                r = command(path, "--library", "--check", "--ir-split", *args)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn("Traceback", r.stderr)
            for args in (
                (),
                ("--ir-sum",),
                ("--no-ir-pack", "--no-compact"),
                ("--ir-count", "--ir-sum"),
            ):
                r = command(path, "--inspect", "--library", *FLAGS, *args)
                self.assertEqual(r.returncode, 0, r.stderr)
                item = json.loads(r.stdout)["calibrate"]
                self.assertTrue(item["may_trap"])
                self.assertEqual(len(item["placement"]), 1)
                self.assertTrue(item["ir"]["split"]["applied"])
                self.assertTrue(item["ir"]["fusion"]["applied"])
                self.assertNotIn("nova_lane", r.stdout)
            path.write_text(SENSOR.replace("alerts + 1", "unknown"))
            a = command(path, "--check", "--library", *FLAGS[:-1])
            b = command(path, "--check", "--library", *FLAGS)
            self.assertEqual((a.returncode, a.stderr), (b.returncode, b.stderr))
            self.assertIn("unknown", a.stderr)


PORTABLE = """#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline))
#endif
static """
