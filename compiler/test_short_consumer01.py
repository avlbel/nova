"""Protect zero input and failed nested calls in both short-consumer variants."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

ROOT = Path(__file__).resolve().parent / "versus_c/consumer"


class ShortConsumerTests(unittest.TestCase):
    def execute(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=ROOT, timeout=60, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_compiler(self):
        self.assertIn("21 programs", self.execute("short_check.py"))

    def test_aggregate(self):
        self.execute("-c", """
from short_results import starts_at
from short_run import REPS
assert starts_at(set(), REPS) == 1
assert starts_at({4,6}, REPS) == 7
assert starts_at({3,64,65}, REPS) == 1024
assert starts_at({8191}, REPS) is None
""")
