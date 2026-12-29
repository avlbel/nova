"""Reaudit saved Zed pairs, input and ABI templates without requiring a Zed installation."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "trials/retry/zed"


class ZedRetry(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=HERE, capture_output=True,
                   text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_six_exports_per_workload(self):
        self.invoke("""
from series import bridge, config
for block in range(-1,6):
    text=bridge.source(*config("W",block))
    assert text.count("match outData(")==6 and text.count("x127: u64")==1
    assert "TTL" not in text and "DAILY" not in text
    assert bridge.adapter().count("ops[")==128
""")

    def test_paired_coverage_and_rss(self):
        self.invoke("""
from review import *
from collections import Counter
data=verify(Path("runs"))
stats=report(*data)
assert stats==json.loads(Path("score/report.json").read_text())
assert len(data[0])==144 and all(r["valid_rss"] for r in stats.values())
for seed in SEEDS:
    items=Counter(r[2:] for r in schedule(seed))
    assert len(items)==144 and set(items.values())=={12}
""")

    def test_trial_seal_after_loading_earlier_clients(self):
        self.invoke("""
from series import TRIAL
from pathlib import Path
import sys
import submissions, wq_price, wq_measure
sys.path.insert(0,str(TRIAL/"forms"))
import study
for tool in (submissions,wq_measure,wq_price,study):
    assert Path(tool.verify.__code__.co_filename).resolve()==(TRIAL/"seal.py").resolve()
study.verify()
""")
