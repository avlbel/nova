"""Cross-compiler fixtures and bounded change contracts. No external toolchain needed."""
from pathlib import Path
import tempfile
import unittest

from impact.audit.change import check, judge
from impact.audit.verify import DOMAIN, Failure
from impact.witness.examples import texts
from versus_c.calls import measure
from versus_c.rattle.compare import prepare, prerequisites


class RattleTests(unittest.TestCase):
    def test_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"packages"
            prepare(root)
            for task, expr in measure.TASKS.items():
                folder = root/task
                self.assertEqual((folder/"driver.c").read_bytes(), (measure.P1/"driver.c").read_bytes())
                code = (folder/"src/kernel.rs").read_text()
                self.assertIn(f"total += {expr};", code)
                self.assertIn("unsafe { std::slice::from_raw_parts(data, n) }", code)
                self.assertIn("rattle_join(", (folder/"BUILD.bazel").read_text())
            with self.assertRaises(FileExistsError):
                prepare(root)
            with self.assertRaisesRegex(FileNotFoundError, "build/rattle"):
                prerequisites(root)


class ChangeTests(unittest.TestCase):
    def test_required_and_collateral(self):
        raw = [s.encode() for s in texts("double")]
        self.assertEqual(check(raw, (463, 15, 16))[0], 2)
        code, result = check(raw, (463, 15, 16), run=True)
        self.assertEqual(code, 1)
        self.assertTrue(result["required"])
        self.assertEqual(result["other_count"], 2)
        self.assertEqual([row["x"] for row in result["examples"]], [926, 927])

    def test_isolated_change(self):
        raw = [s.replace("core(x / 2)", "8").encode() for s in texts("double")]
        code, result = check(raw, (463, 15, 16), run=True)
        self.assertEqual((code, result["status"], result["other_count"]), (0, "matches-on-domain", 0))

    def test_boundaries_and_partial(self):
        for x in (0, 2047):
            a = [0]*len(DOMAIN)
            b = a.copy()
            b[x] = 1
            self.assertEqual(judge(a, b, (x, 0, 1))[0], 0)
            self.assertEqual(judge(a, b, (x, 2, 1))[0], 1)
            self.assertEqual(judge(a, a, (x, 0, 1))[0], 1)
            with self.assertRaises(Failure):
                judge(a, b[:-1], (x, 0, 1))
        for request in ((2048, 1, 2), (-1, 1, 2), (0, 0, 0), (0, 0, 2**64)):
            self.assertEqual(check([], request, run=True)[0], 2)

    def test_diagnostic_and_failed_requirement(self):
        raw = [s.encode() for s in texts("late")]
        code, result = check(raw, (0, 2, 3), run=True)
        self.assertEqual(code, 1)
        self.assertFalse(result["required"])
        self.assertEqual(result["examples"][0]["x"], 317)
        self.assertNotEqual(result["examples"][0]["before"], result["examples"][0]["after"])
        self.assertEqual(check([s.encode() for s in texts("bad")], (0, 1, 2), run=True)[0], 2)


class JointSeriesTests(unittest.TestCase):
    def test_external_mode_cannot_skip_a_task(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(measure.os, "sched_setaffinity"), \
                patch.object(measure, "environment", return_value={}), \
                patch.object(measure, "inputs", return_value=[]), \
                patch.object(measure, "build", return_value=([], [], {})):
            with self.assertRaises(AssertionError):
                measure.bench(Path(tmp)/"out", Path(tmp), {("repeat", "partial"): None})
            self.assertFalse((Path(tmp)/"out").exists())

    def test_roundtrip_with_synthetic_clock(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        fixture = dict(order="random", count=0, repeat=0, same=0, different=0)
        base = {(t, m): None for t in measure.TASKS for m in measure.MODES}
        extra = {(t, "synthetic"): None for t in measure.TASKS}
        log = StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(measure.os, "sched_setaffinity"), \
                patch.object(measure, "environment", return_value={}), \
                patch.object(measure, "inputs", return_value=[fixture]), \
                patch.object(measure, "build", return_value=([{"test": 1}], [{"test": 1}], base)), \
                patch.object(measure, "invoke", return_value=(1, 1)), \
                patch.object(measure, "ROUNDS", 2), patch.object(measure.sys, "stderr", StringIO()):
            root = Path(tmp)/"out"
            measure.bench(root, Path(tmp), extra, {"test": True})
            with redirect_stdout(log):
                measure.report(root, measure.MODES+("synthetic",))
            self.assertIn("different synthetic vs C", log.getvalue())
            with self.assertRaises(AssertionError):
                measure.report(root)
