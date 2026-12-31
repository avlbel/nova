"""Keep the whole-program controls tied to the programs that passed the A6 cases."""
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest


LAB = Path(__file__).resolve().parent / "alpha/clients"


class PortTime(unittest.TestCase):
    def invoke(self, folder, *args):
        return sp.run([sys.executable, "-EBS", "evaluate_ports.py", folder, *args],
                      cwd=LAB, capture_output=True, timeout=30)

    def test_receipts(self):
        for args, file in [([], "acceptance.txt"), (["--csv"], "acceptance.csv")]:
            p = self.invoke("acceptance", *args)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout, (LAB / file).read_bytes())

    def test_rss_of_baseline_in_main_pairs(self):
        with TemporaryDirectory() as work:
            folder = Path(work) / "copy"
            shutil.copytree(LAB / "acceptance", folder)
            path = folder / "1/pairs.csv"
            rows = path.read_text().splitlines()
            fields = rows[1].split(",")
            tag = fields[3]
            fields[-2] = "65536"
            rows[1] = ",".join(fields)
            path.write_text("\n".join(rows) + "\n")
            p = self.invoke(folder)
            self.assertEqual(p.returncode, 0, p.stderr)
            row, = [s for s in p.stdout.decode().splitlines() if s.startswith(tag + " ")]
            self.assertEqual(row.split()[-1], "65536")

    def test_bad_evidence(self):
        with TemporaryDirectory() as work:
            folder = Path(work) / "copy"
            shutil.copytree(LAB / "acceptance", folder)
            warm = folder / "1/warm.json"
            original = warm.read_bytes()
            rows = json.loads(original)
            for bad in (rows[:-1], [rows[1], *rows[1:]], [dict(rows[0], rss=0), *rows[1:]]):
                warm.write_text(json.dumps(bad))
                self.assertNotEqual(self.invoke(folder).returncode, 0)
            warm.write_bytes(original)
            # Forged but mutually consistent hashes across both builds.
            for path in folder.glob("*/builds.json"):
                rows = json.loads(path.read_bytes())
                for row in rows:
                    if row["task"] == "R" and row["variant"] == "owner":
                        row["sha256"] = "0" * 64
                path.write_text(json.dumps(rows))
            self.assertNotEqual(self.invoke(folder).returncode, 0)
