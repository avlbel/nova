"""Audit the closed-prefix experiment without running toolchains or timers."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "digitmask"


class ClosedPrefix(unittest.TestCase):
    def check(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=HERE, capture_output=True,
                   text=True, timeout=40)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_pairs(self):
        self.check("check_timing.py")

    def test_disassembly(self):
        self.check("footprint.py")

    def test_guard_and_unchanged_arms(self):
        self.check("-c", """
from correctness import pair, edges
from candidate import compare
for task,source in compare.sources().items():
    assert len(list(edges(task)))==8
    for positive in (source,compare.padded(source)):
        old,new = pair(positive)
        assert old[2]["applied"] and new[2]["applied"]
        assert old[1].count("nv_take")==0
        assert new[1].count(" & -nv_take")==len(old[2]["fields"])
    bad = source.replace("524288","1",1)
    old,new = pair(bad)
    assert old==new and old[2]["reason"]=="same radix"
""")

    def test_reference_width(self):
        self.check("-c", """
import wide
old = wide.timing.expected_builds(wide.timing.sources())
with wide.experiment():
    sources = wide.sources()
    new = wide.expected(sources)
    assert len(list(wide.rt.schedule(201781)))==1024
    for task in wide.rt.TASKS:
        assert sources[task,"wide"]==sources[task,"c"].replace("int32_t count","size_t count")
        assert new[task,"wide"]["unit"]!=new[task,"c"]["unit"]
        for mode in ("c","mask"):
            assert new[task,mode]["unit"]==old[task,mode]["unit"]
""")
