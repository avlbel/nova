"""Check quartet ordering, paired denominators, both clocks and sensor errors."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/octets"


class TimingCalibration(unittest.TestCase):
    def invoke(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB, check=True,
                      capture_output=True, timeout=30).stdout

    def test_denominators(self):
        self.invoke("-c", """
from calibrate import *
# A1=2, B1=8, B2=6, A2=6 for wall. CPU reverses the relative speed.
ab = [(2,10,1),(8,5,1),(6,2,1),(6,4,1)]
ba = [ab[i] for i in [1,0,3,2]]
for d, samples in [("ABBA",ab), ("BAAB",ba)]:
    clock = estimate([(d,samples)], 0)
    assert clock["pair"] == 2.5 and clock["quad"] == 1.75
    assert clock[d[:2]] == 4 and clock[d[2:]] == 1
    assert set(estimate([(d,samples)], 1).values()) == {.5}
assert error([dict(x=x) for x in [.95,1,1.05]], "x")[0] == 0
assert error([dict(x=x) for x in [.949,1,1.051]], "x")[0] == 2
""")

    def test_order(self):
        self.invoke("-c", """
from calibrate import *
ids = expected()
for seed in SEEDS:
    for control, n in [(True,92), (False,36)]:
        rows = list(schedule(ids,control,seed))
        assert len(rows) == len(set(rows)) == n*16
        groups = defaultdict(list)
        for i,t,k,a,b,d in rows:
            assert (a == b) == control and (t,a) in ids and (t,b) in ids
            groups[t,k,a,b].append(d)
        assert len(groups) == n
        assert all(Counter(group) == {"ABBA":8,"BAAB":8} for group in groups.values())
""")

    def test_refusals(self):
        self.invoke("-c", """
from calibrate import *
from quartets import counters
import subprocess
row=(0,"W","text","wc-plain","wc-bytes","ABBA")
line=["0",*row[1:]]+["1"]*12
assert decode(iter([HEADER,line]),[row])
for lines in [[],[line,line],[line[:-1]],[line+["1"]],[line[:-1]+["0"]],
              [line[:5]+["BAAB"]+line[6:]]]:
    try: decode(iter([HEADER,*lines]),[row])
    except (ValueError,AssertionError): pass
    else: raise AssertionError(lines)
for data in [b"1 0 1\\n",b"1 2\\n",b" 1 1 1\\n",b"1 1 1\\nerror"]:
    try: counters(subprocess.CompletedProcess([],0,stderr=data))
    except (ValueError,AssertionError): pass
    else: raise AssertionError(data)
""")

    def test_receipts(self):
        for args, name in (([], "report.txt"), (["--csv"], "medians.csv")):
            actual = self.invoke("calibrate.py", "timing/results", *args)
            self.assertEqual(actual, (LAB / "timing" / name).read_bytes())
