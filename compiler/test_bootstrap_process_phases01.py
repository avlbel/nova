"""One ordinary launch, a repeated check, and a balanced schedule."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ProcessPhases(TestCase):
    def test_child(self):
        with tempfile.TemporaryDirectory() as work:
            p = sp.run([sys.executable, "-S", LIB / "process_phases.py", "--smoke", Path(work)],
                       text=True, capture_output=True, timeout=90)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("verified 12 calls", p.stdout)
            self.assertIn("rejected 6 faults", p.stdout)
            self.assertIn("balanced 12288", p.stdout)

    def test_paired_audit(self):
        # Fabricated non-timing data keep both validators in the ordinary suite.
        script = """
import contextlib, csv, io, json, sys
from pathlib import Path
import process_phases as p
import process_audit as audit

root = Path(sys.argv[1])
ref, _, signatures = p.indexed_cpu.baseline(p.indexed_cpu.results())
meta = dict(p.metadata(ref, 1), revision="0"*40)
(root/"host.json").write_text(json.dumps(meta))
rows = []
for event in p.schedule(1):
    _, _, name, key, mode, copy = event
    steps = [copy * 1000, 1000] * 7 if mode == "worker" else [0]*14
    rows.append([*event, signatures[name][key], 20000, 10, 4, 2500, *steps])

def save(data):
    with (root/"run.csv").open("w") as stream:
        csv.writer(stream).writerows([p.HEADER, *data])

save(rows)
reports = []
for check in p.report, audit.check:
    with contextlib.redirect_stdout(io.StringIO()) as out:
        check(root, 1)
    reports.append(out.getvalue())
assert reports[0] == reports[1]
worker = next(i for i, r in enumerate(rows) if r[4] == "worker")
fresh = next(i for i, r in enumerate(rows) if r[4] == "fresh")
for pos, col, bad in [(0, 6, "wrong"), (0, 8, -1), (fresh, 11, 3), (worker, 7, 2),
                       (worker, 12, 0), (worker, 5, 3), (worker, 12, 14000), (0, 0, "ba")]:
    data = [r[:] for r in rows]
    data[pos][col] = bad
    save(data)
    for check in p.read, audit.read:
        try:
            check(root, 1)
        except AssertionError:
            continue
        raise AssertionError((pos, col, bad, check))
"""
        with tempfile.TemporaryDirectory() as work:
            p = sp.run([sys.executable, "-S", "-c", script, work], cwd=LIB,
                       text=True, capture_output=True, timeout=90)
            self.assertEqual(p.returncode, 0, p.stderr)
