"""Sanity checks for the native loop and its predeclared gates, no Zed or C compiler."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "trials/retry/loops"


class NativeWalletLoops(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=HERE, capture_output=True,
                   text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_driver_order_and_build_coverage(self):
        self.invoke("""
from collections import Counter
from loop_bench import *
assert len(check_sources())==len(keys())==96
for seed in SEEDS:
    items=Counter(r[2:] for r in schedule(seed))
    assert len(items)==576 and set(items.values())=={12}
""")

    def test_owner_does_not_change_adapter(self):
        self.invoke("""
from loop_bench import *
from cards import digest
from desk import read_log,replay
from records import LIVE
seat="p00"
s=replay(seat,read_log(LIVE,seat))
for t in TASKS:
    for name in ("stock","owner"):
        code,plan=source(t,{s.group:s.commits["W"]},s.group,name)
        assert code.endswith(wrapper(t,True)) and "<bridge>" not in plan
        assert digest(code.encode())==check_sources()[t,"gcc",s.group,name]
""")

    def test_verdict_needs_both_tasks(self):
        self.invoke("""
from assess import *
cells=[dict(task=t,ratio=1,name="inplace",base="inplace") for t in TASKS for _ in range(48)]
rows=[dict(task=t,name="owner",peak=32768,cc=cc,size=1.5,cost=2,
           worst=1.1,second=1.1,to_stock=.5) for t in TASKS for cc in CC]
valid=dict.fromkeys(TASKS,True)
assert verdict(cells,rows,valid)["candidate"]
rows[0]["cost"]=2.01
assert not verdict(cells,rows,valid)["candidate"]
""")
