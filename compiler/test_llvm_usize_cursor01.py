"""Verify the frozen D93 controls without running compilers or measuring time."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "versus_c/llvm01"


@unittest.skipUnless(sys.platform.startswith("linux") and sys.byteorder == "little", "Linux LE")
class CursorControls(unittest.TestCase):
    def test_isolation(self):
        code = """
import usize_factors as f

f.presuppositions()
assert f.manual("owner") == f.SOURCE
for mode in f.CB:
    text = f.manual(mode)
    assert text.partition("size_t t26=v24;")[2] == f.SOURCE.partition("size_t t26=v24;")[2]
    assert ('"8:13"' in text) == ('"9:21"' in text) == (mode in ("owner", "fields"))
    body = text.partition("for(;;){")[2].partition("size_t t26=v24;")[0]
    assert ("v3->len" in body) == ("v3->data" in body) == (mode in ("owner", "bound"))
    assert '"6:20"' in body and '"11:16"' in body
f.SOURCE += " "
try:
    f.manual("both")
except AssertionError:
    pass
else:
    raise AssertionError("accepted a different module")
"""
        sp.run([sys.executable, "-BS", "-c", code], cwd=HERE, check=True, timeout=30)
        sp.run([sys.executable, "-BS", "usize_cursor_cases.py"], cwd=HERE,
               stdout=sp.PIPE, check=True, timeout=60)

    def test_replay(self):
        p = sp.run([sys.executable, "-BS", "usize_factors.py"], cwd=HERE,
                   stdout=sp.PIPE, text=True, timeout=120, check=True)
        for seed in (28241, 28242):
            self.assertIn(f"seed {seed} pairs 34560", p.stdout)
        self.assertIn("both series GCC both", p.stdout)
