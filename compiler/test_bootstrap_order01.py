"""B4 determines the order of signature, body and cycle checks on Nova."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class CallOrder(TestCase):
    def test_graph(self):
        self.check_script("order_check.py")

    def test_diagnostics(self):
        self.check_script("order_use.py")

    def test_schedule_emits_split_fallback(self):
        src = LIB.parent / "versus_c/integration/sensor.nova"
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, LIB / "tree_host.py", folder, "--schedule"],
                   check=True, stdout=sp.PIPE, timeout=180)
            flags = ["--library", "--opt-ir", "--ir-fusion", "stream", "--ir-split"]
            for mode in ("--emit-c", "--inspect"):
                with self.subTest(mode=mode):
                    def output(host):
                        return sp.check_output(
                            [*cmd, host / "nova01.py", *flags, mode, src], timeout=30
                        )

                    expected, actual = output(LIB.parent), output(folder)
                    if mode == "--emit-c":
                        self.assertEqual(actual.count(b"static size_t nova_slow_calibrate("), 1)
                        sp.run(["gcc", "-std=c11", "-pedantic-errors", "-fsyntax-only",
                                "-x", "c", "-"], input=actual, check=True, timeout=30)
                    self.assertEqual(actual, expected)

    def check_script(self, name):
        run = sp.run(
            [sys.executable, "-S", LIB / name, "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
