"""Audit the recorded A5 groups and prove that missing or reordered pairs fail."""
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest


LAB = Path(__file__).resolve().parent / "alpha/clients"


class ClientTime(unittest.TestCase):
    def invoke(self, folder, *args):
        return sp.run([sys.executable, "-EBS", "audit.py", folder, *args],
                      cwd=LAB, capture_output=True, timeout=30)

    def test_receipts(self):
        for args, file in [([], "report.txt"), (["--csv"], "medians.csv")]:
            p = self.invoke("time", *args)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout, (LAB / file).read_bytes())

    def test_bad_rows(self):
        with TemporaryDirectory() as work:
            folder = Path(work) / "copy"
            shutil.copytree(LAB / "time", folder)
            target = folder / "1/self.csv"
            rows = target.read_text().splitlines(keepends=True)
            for bad in (rows[:-1], [rows[0], rows[2], rows[1], *rows[3:]],
                        [rows[0], rows[1].rsplit(",", 1)[0] + ",0\n", *rows[2:]]):
                target.write_text("".join(bad))
                self.assertNotEqual(self.invoke(folder).returncode, 0)
