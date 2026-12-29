"""Audit recorded Array<usize> workloads. No timers, compilers or external kits."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "versus_c/llvm01"


@unittest.skipUnless(sys.platform.startswith("linux") and sys.byteorder == "little", "Linux LE")
class WordCompaction(unittest.TestCase):
    def test_paired_runs(self):
        for command, lines in (
            ("usize_time.py", ("seed 28241 pairs 19008", "seed 28242 pairs 19008", "both series GCC owner")),
            ("usize_foreign.py", ("pairs 28241 13824", "pairs 28242 13824")),
        ):
            with self.subTest(command=command):
                p = sp.run([sys.executable, "-BS", command], cwd=HERE, check=True,
                           timeout=120, text=True, stdout=sp.PIPE)
                for line in lines:
                    self.assertIn(line, p.stdout)

    def test_same_samples_and_changed_schedule(self):
        # Even with a new checksum, a different order in the first pair must be rejected.
        code = """
import csv
from pathlib import Path
import shutil
import tempfile
import usize_time as t
import usize_foreign as f

for real, subdir in zip(t.ROOTS, f.SEEDS, strict=True):
    assert (real / 'inputs.csv').read_bytes() == (f.HERE / 'usize-foreign' / subdir / 'inputs.csv').read_bytes()
    assert f.digest((real / 'usize_b4.c').read_bytes()) == f.OWNER
with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    for name in t.FILES:
        shutil.copyfile(t.ROOTS[0] / name, root / name)
    study = t.read_study(root)
    with (root / 'timing.csv').open(newline='') as inp:
        rows = list(csv.DictReader(inp))
    rows[0]['flip'] = str(1 - int(rows[0]['flip']))
    with (root / 'timing.csv').open('w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (root / 'SHA256SUMS').write_text(t.manifest(root))
    try:
        study.replay(root)
    except AssertionError:
        pass
    else:
        raise AssertionError('accepted changed pair order')
"""
        sp.run([sys.executable, "-BS", "-c", code], cwd=HERE, check=True, timeout=120)
