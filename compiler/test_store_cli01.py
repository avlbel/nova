"""The Store size probe is independent from ordinary --inspect."""

import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

from impact.samples import examples

HERE = Path(__file__).parent
CLI = HERE / "nova01.py"
BEFORE, AFTER = examples()["layout"]


class StoreCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "sample.nova"
        self.src.write_text(AFTER)
        self.out = self.root / "out.json"
        self.out.write_bytes(b"keep")

    def invoke(self, *args, empty=False, status=0):
        env = dict(os.environ, PATH="") if empty else None
        result = sp.run(
            [sys.executable, "-S", CLI, "--library", self.src, *args],
            capture_output=True,
            env=env,
            timeout=30,
            cwd=self.root,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        if status:
            self.assertFalse(result.stdout)
            self.assertEqual(self.out.read_bytes(), b"keep")
        else:
            self.assertFalse(result.stderr)
        return result

    def test_default_and_explicit(self):
        for text, expected in ((BEFORE, "Index"), (AFTER, "Full")):
            self.src.write_text(text)
            for args in ([], ["--opt-ir"], ["--opt-ranges"], ["--no-compact"]):
                with self.subTest(expected=expected, args=args):
                    plain = self.invoke("--inspect", *args, empty=True)
                    rich = self.invoke("--inspect", "--store-layout", *args)
                    data = json.loads(rich.stdout)
                    (entry,) = data["leaf"].pop("store_layout")
                    self.assertEqual(data, json.loads(plain.stdout))
                    self.assertEqual(
                        entry["selected"]["layout"],
                        "Full" if "--no-compact" in args else expected,
                    )

    def test_paths_and_failures(self):
        args = ["--inspect", "--store-layout", "-o", self.out]
        self.invoke(*args, empty=True, status=1)
        self.invoke(*args, "--backend", "llvm", status=2)
        self.invoke("--store-layout", "--check", status=2)
        self.invoke("--inspect", "--store-layout", "-o", self.src, status=2)
        self.assertEqual(self.src.read_text(), AFTER)
        self.assertFalse(self.invoke(*args).stdout)
        self.assertIn("store_layout", json.loads(self.out.read_bytes())["leaf"])

    def test_source_error_before_probe(self):
        self.src.write_text("fn bad() -> i32 { return true }")
        err = self.invoke(
            "--inspect",
            "--store-layout",
            "--diagnostics=json",
            "-o",
            self.out,
            empty=True,
            status=1,
        )
        self.assertEqual(json.loads(err.stderr)["code"], "E_TYPE")

    def test_borrow_checked_before_store_probe(self):
        from test_borrow_exit01 import EARLY, ROW

        args = ["--inspect", "--store-layout", "--diagnostics=json"]
        for flags in ([], ["--opt-ir"]):
            with self.subTest(flags=flags):
                self.src.write_text(AFTER + "\n" + ROW + EARLY)
                report = json.loads(self.invoke(*args, *flags).stdout)
                self.assertNotIn("store_layout", report["route"])
                (site,) = report["leaf"]["store_layout"]
                self.assertEqual(site["reason"]["code"], "nonzero_u32_id_unproved")
                # Removing the exit restores a real borrow conflict. Even
                # with no cc on PATH it must win over the earlier Store probe.
                self.src.write_text(AFTER + "\n" + ROW + EARLY.replace("return 12", ""))
                failed = self.invoke(
                    *args, *flags, "-o", self.out, empty=True, status=1
                )
                error = json.loads(failed.stderr)
                self.assertEqual(error["code"], "E_BORROW")
                self.assertEqual(
                    [x["role"] for x in error["related"]], ["borrow", "use"]
                )

    def test_delta_unknown(self):
        bad = self.root / "bad.nova"
        bad.write_text("fn bad() -> i32 { return missing() }")
        for a, b, side in ((self.src, bad, b"after"), (bad, self.src, b"before")):
            result = sp.run(
                [sys.executable, "-S", HERE / "impact/store_delta.py", a, b],
                capture_output=True,
                timeout=30,
                cwd=self.root,
            )
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertIn(side, result.stderr)
            self.assertIn(b"E_UNKNOWN", result.stderr)
