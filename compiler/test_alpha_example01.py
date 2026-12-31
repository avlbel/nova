"""Selected examples of binary first-difference evidence on a fixed Nova library."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/example"


class CompareFiles(unittest.TestCase):
    def invoke(self, script):
        sp.run([sys.executable, "-EBS", "-c", script], cwd=LAB, check=True,
               capture_output=True, timeout=60)

    def test_examples(self):
        self.invoke("""
from example import *
assert expected(b"A\\n",b"A\\n",b"\\nA") == b"1\\n-\\n0 65 10\\n"
assert expected(b"\\nA",b"A\\n",b"\\nA") == b"2\\n0 10 65\\n-\\n"
assert expected(b"",b"",b"") == b"3\\n-\\n-\\n"
assert expected(b"a",b"a\\0",b"") == b"0\\n1 256 0\\n0 97 256\\n"
for w,a,b in cases():
    line,left,right = expected(w,a,b).splitlines()
    assert int(line) == (w == a) + 2*(w == b)
    for x, row in ((a,left),(b,right)):
        if x == w:
            assert row == b"-"
            continue
        i,c,d = [int(k) for k in row.split()]
        assert w[:i] == x[:i] and i <= min(len(x), len(w))
        assert c == (w[i] if i < len(w) else 256)
        assert d == (x[i] if i < len(x) else 256)
        assert c != d
""")

    def test_block_edges(self):
        self.invoke("""
from example import *
with TemporaryDirectory() as work:
    tmp = Path(work)
    mod = tmp / "combined.nova"
    mod.write_bytes((LAB/"library/decimal.nova").read_bytes() + (ROOT/"compare.nova").read_bytes())
    unit = run([sys.executable, "-EBS", LAB.parent/"nova01.py", "--library", "--emit-c", mod])
    exe = tmp/"probe"
    build(exe, unit + (ROOT/"files.h").read_bytes(), "cc", False, ["-DEXAMPLE_BLOCK=17"])
    paths = [tmp/letter for letter in "WAB"]
    assert test(exe, paths, cases()) == {"0":113, "1":45, "2":24, "3":16}
    assert errors(exe, paths) == 7
""")
