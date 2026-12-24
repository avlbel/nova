"""An isolated process may check multiple libraries. No semantic state is shared."""

from pathlib import Path
import json
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).parent / "bootstrap"


class Series(TestCase):
    def test_collect_each(self):
        # Observe actual full collections without depending on the in-file spelling.
        source = LIB.parent / "examples/v01/choose.nova"
        probe = """
import gc, runpy, sys
gc.disable()
seen = []
def record(phase, info):
    if phase == "stop" and info["generation"] == 2:
        seen.append(1)
gc.callbacks.append(record)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
assert len(seen) == 3, seen
"""
        p = sp.run([sys.executable, "-S", "-c", probe, LIB / "series.py",
                    "check", source, source, source], capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([json.loads(r)["status"] for r in p.stdout.splitlines()], [0] * 3)

    def test_isolation(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder / "a").write_text("fn f()->i32{return 3}")
            (folder / "b").write_text("fn f(")
            (folder / "c").write_text("fn f()->i32{return true}")
            for mode in ("check", "inspect"):
                args = [sys.executable, "-S", LIB / "series.py", mode]
                names = ["a", "b", "c", "a"]
                p = sp.run([*args, *names], cwd=folder, capture_output=True, timeout=30)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                rows = [json.loads(line) for line in p.stdout.splitlines()]
                self.assertEqual([r["source"] for r in rows], names)
                self.assertEqual([r["status"] for r in rows], [0, 1, 1, 0])
                self.assertEqual(rows[0], rows[-1])
                self.assertEqual(bool(rows[0]["stdout"]), mode == "inspect")
                self.assertEqual([json.loads(r["stderr"])["code"] for r in rows[1:3]],
                                 ["E_SYNTAX", "E_TYPE"])
                for bad in ([], ["a"] * 17):
                    q = sp.run([*args, *bad], cwd=folder, capture_output=True, timeout=30)
                    self.assertEqual((q.returncode, q.stdout), (2, b""))
