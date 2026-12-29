"""Replays for the isolated Wallet compilation study and Queue syntax comparison."""
import os
from pathlib import Path
import subprocess as sp
import sys
from unittest import TestCase

ROOT = Path(__file__).parent / "trials/retry"


class WalletQueueFollowup(TestCase):
    def run_script(self, folder, *args):
        env = os.environ.copy()
        env.pop("NOVA_RETRY_ROOT", None)
        p = sp.run([sys.executable, "-BS", *args], cwd=ROOT/folder, env=env,
                   capture_output=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_orders_and_bad_csv(self):
        self.run_script("targeted", "check_cost.py")

    def test_limits_and_original_exports(self):
        self.run_script("targeted", "-c", r"""
from check_targeted import control, inputs
from cost import TASKS, units, module
files = inputs()
for task in TASKS:
    control(files[0], task)
    chunks, names = units(module(task,files[0]),task)
    assert len(set(chunks.values())) == 3 and len(names) == 26
""")

    def test_only_the_syntax_control_is_expanded(self):
        self.run_script("syntax", "-c", r"""
import json
from pathlib import Path
from branches import programs, digest
from retry_if import check, explicit, c11, lex, edit, source, read_log, LIVE, REJECT, SEATS
rows = json.loads(Path("results.json").read_text())["pairs"]
samples = list(programs(rows))
assert len(samples) == 8
data = [json.loads(row) for row in Path("native.jsonl").read_text().splitlines()]
expected = [[seat,kind,digest(raw),mode,dict(probe="ok",short="ok",wide="ok",churn="ok")]
            for seat,kind,raw in samples for mode in ("native","san")]
assert data == expected
for row,seat in zip(rows,SEATS,strict=True):
    a,b = [edit("Q",source("Q",-1),r["args"][1]) for r in read_log(LIVE,seat)[1:3]]
    assert check(a)==REJECT and check(b)=="ok"
    fixed = explicit(a.decode())
    assert lex(fixed) != lex(b.decode())
    assert row["generated_c_sha256"] == [digest(c11(s).encode()) for s in (fixed,b.decode())]
""")
