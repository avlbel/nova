"""Regression tests for the optional guarded range pass."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from nova01 import Compiler

WORK = (Path(__file__).parent / "bench01" / "work.nova").read_text()
SAMPLE = """fn weighted(count: usize, bias: usize) -> usize {
    var data = Array<usize>()
    var cursor: usize = 0
    while cursor < count {
        data.push((cursor + bias) % 17)
        cursor = cursor + 1
    }
    cursor = 0
    var acc: usize = 0
    while cursor < count {
        acc = acc + data[cursor] * 3
        cursor = cursor + 1
    }
    return acc
}"""


class RangeTests(unittest.TestCase):
    def execute(self, source, probe, trap=None):
        code = Compiler(source, opt_ranges=True).build(True)
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(
                ["cc", "-std=c11", "-O3", "-pedantic-errors", "-DNOVA_CAP=512",
                 "-x", "c", "-", "-o", "app"],
                cwd=d, input=code + "\n#include <assert.h>\nint main(void){\n"
                + probe + "\n}\n", check=True, text=True,
            )
            p = subprocess.run(["./app"], cwd=d, text=True, capture_output=True,
                               timeout=15)
            if trap:
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("Nova trap: " + trap, p.stderr)
            else:
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_inference(self):
        comp = Compiler(SAMPLE, opt_ranges=True)
        code = comp.build(True)
        guards = comp.info["weighted"]["range_guards"]
        self.assertIn("v_count <= NOVA_LIMIT(size_t)", guards)
        fast = code.split("size_t fn_weighted(")[1]
        self.assertNotIn("index_of(", fast)
        self.assertNotIn('"overflow"', fast)
        self.assertNotIn("resize_frame(", fast)
        self.assertIn("return slow_weighted", fast)
        self.assertNotIn("slow_weighted", Compiler(SAMPLE).build(True))

    def test_differential(self):
        probe = """
size_t sizes[] = {0, 1, 2, 15, 255, 256, 257, 511, 512};
size_t seeds[] = {0, 19, 16777215, 16777216, 16777217};
for (size_t i=0; i<9; i++) for (size_t j=0; j<5; j++) {
    size_t n = sizes[i], seed = seeds[j];
"""
        for fn in ("scan", "pair", "scratch", "compact", "weighted"):
            probe += f"assert(fn_{fn}(n, seed) == slow_{fn}(n, seed));\n"
        self.execute(WORK + "\n" + SAMPLE, probe + "}")

    def test_capacity_fallback(self):
        self.execute(SAMPLE, "fn_weighted(513, 0);", "stack capacity")

    def test_overflow_fallback(self):
        self.execute(SAMPLE, "fn_weighted(2, SIZE_MAX);", "overflow")

    def test_uncertain_index(self):
        bad = SAMPLE.replace("data[cursor]", "data[cursor + 1]")
        self.execute(bad, "fn_weighted(3, 0);", "index out of range")

    def test_unsupported(self):
        for old, new in [
            ("data[cursor]", "data[count - cursor]"),
            ("cursor + 1", "cursor + 2"),
            ("cursor = 0", "cursor = 1"),
            ("acc + data[cursor] * 3", "acc + acc + 2"),
            ("* 3", "* 18446744073709551615"),
            ("acc = acc", "let alias = acc\n        acc = acc"),
            ("data.push", "if cursor == 1 { break }\n        data.push"),
            ("data.push", "data.push(cursor)\n        data.push"),
        ]:
            with self.subTest(new=new):
                source = SAMPLE.replace(old, new)
                self.assertEqual(Compiler(source, opt_ranges=True).build(True),
                                 Compiler(source).build(True))

    def test_pool_unchanged(self):
        comp = Compiler(WORK, opt_ranges=True)
        comp.build(True)
        self.assertEqual(comp.info["pool"]["range_guards"], [])
