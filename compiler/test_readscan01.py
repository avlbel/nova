"""Non-writer byte scans, scalar fallback and bounds."""

import os
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler
from versus_c.scan import run

SOURCE = (run.HERE / "work.nova").read_text()


def compile_work(source):
    compiler = Compiler(source, opt_ranges=True, opt_scans=True)
    code = compiler.build(True)
    return compiler.info, code


class ReadScanTests(unittest.TestCase):
    def test_plans(self):
        info, code = compile_work(SOURCE)
        (plan,) = info["strings"]["byte_scans"]
        self.assertEqual((plan["stops"], plan["below"]), ([34, 92], 32))
        for name, stop in [("logs", 10), ("matches", 69)]:
            (plan,) = info[name]["byte_scans"]
            self.assertEqual(plan["stops"], [stop])
        self.assertIn("scan_text_len(v_s)", code)
        self.assertNotIn("scan_text_len", Compiler(SOURCE, opt_ranges=True).build(True))
        self.assertNotIn("byte_scans", info["keep"])

    def test_refuse_unsafe_rewrites(self):
        for old, new in [
            ("b < 32", "b <= 32"),
            ("b < 32", "b < 256"),
            ("b < 32", "b < result"),
            ("b == 92", "b == 34"),
            ("let b = s.byte(i)", "let b = s.byte(i + 1)"),
            ("let n = s.byte_len", "var n = s.byte_len"),
            ("let n = s.byte_len", "let n = s.len"),
            ("b < 32 { break }", "b < 32 { result = result + 1\n break }"),
        ]:
            with self.subTest(new=new):
                info, _ = compile_work(SOURCE.replace(old, new))
                self.assertNotIn("byte_scans", info["strings"])

    def test_differential(self):
        _, code = compile_work(SOURCE)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "generated.h").write_text(code)
            flags = ["-std=c11", "-O2"]
            if os.environ.get("SCAN_SANITIZE"):
                flags += [
                    "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all",
                    "-no-pie",
                ]
            for target in (["-march=native"], ["-U__AVX2__"]):
                app = d / "scans"
                sp.run(
                    ["cc", *flags, *target, "-I", d, "driver.c", "bridge.c", "-o", app],
                    cwd=run.HERE,
                    check=True,
                )
                for op, doc in run.probes():
                    if op != 4:
                        run.verify({"scans": app}, op, doc)
                for size in (31, 32, 33, 63, 64, 65):
                    run.verify(
                        {"scans": app}, 0, run.encoded(["漢" * size, "🙂" * size])
                    )
                    run.verify({"scans": app}, 3, ("🙂e\u0301漢" * size).encode())
