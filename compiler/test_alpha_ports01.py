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
