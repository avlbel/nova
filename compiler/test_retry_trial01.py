"""Small executable controls for the private Wallet and Queue retry trial."""
from pathlib import Path
import shutil
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "trials/retry"


class Trial(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=HERE, text=True,
                   capture_output=True, timeout=45)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_budget_and_replayed_verdict(self):
        self.invoke("from preflight import errors; errors()")

    @unittest.skipUnless(shutil.which("diff") and shutil.which("patch"), "requires GNU diff/patch")
    def test_stale_replacement_and_delivery(self):
        self.invoke("""
from preflight import FORMS, schedule, control
for form in FORMS:
    control(next(k for k, v in schedule().items() if v[2] == form))
""")

    def test_adapter_and_vectors(self):
        self.invoke("""
from cards import digest, HERE
from forge import adapter
from truth import FIELDS
from vectors import make, oracle
import json
manifest = json.loads((HERE / "vectors.json").read_text())
for field in FIELDS:
    assert "s.f_"+field+";" in adapter("W", True)
for t in "WQ":
    rows, data = make(t, "probe")
    assert manifest[t+"-probe.in"] == [len(data), digest(data)]
    reply = oracle(t, 3, rows)
    assert manifest[t+"-probe-3.out"] == [len(reply), digest(reply)]
""")
