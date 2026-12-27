"""One independent B4 decision per source path, even after an error."""

import json
from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class SeriesCheck(TestCase):
    def test_batch(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            kit, series = root / "kit", root / "check series"
            sp.run(["bash", "build_b4.sh", "--profile", "owner", kit], cwd=LIB,
                   check=True, timeout=300, stdout=sp.PIPE)
            sp.run(["bash", "build_series_check.sh", kit, series], cwd=LIB, check=True, timeout=120)
            cases = {"--": b"fn ok(){}", "invalid": b"fn", "file x": b"fn f(){var v=Array<usize>()}"}
            expected = []
            for name, raw in cases.items():
                (root / name).write_bytes(raw)
                single = sp.run([kit / "check"], input=raw, capture_output=True, timeout=10)
                expected.append({"status": single.returncode,
                                 "error": json.loads(single.stderr) if single.stderr else None})
            self.assertEqual([x["status"] for x in expected], [0, 2, 0])
            for n in (1, 16):
                p = sp.run([series, *(list(cases) * n)[:n]], cwd=root, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stderr), (0, b""))
                self.assertEqual(list(map(json.loads, p.stdout.splitlines())), (expected * n)[:n])
            for n in (0, 17):
                p = sp.run([series, *(["--"] * n)], cwd=root, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                self.assertEqual(json.loads(p.stderr)["reason"], "arguments")
            p = sp.run([series, "missing", "--"], cwd=root, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stderr), (1, b""))
            self.assertEqual(list(map(json.loads, p.stdout.splitlines())),
                             [{"status": 1, "error": None}, expected[0]])
