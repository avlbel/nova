"""Frozen Alpha client protocol. No network, tokenizer or native compiler required."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/clients"


class FrozenClients(unittest.TestCase):
    def test_scoring_and_sources(self):
        code = """
from hashlib import sha256
from pathlib import Path
from score import joined, read, score
from send import seats
from inputs import hidden, answer
assert len(list(hidden())) == 356
assert answer("S", b"\\t  a \\t") == b" a "
assert answer("N", b"XXX") == b"2\\n"
assert answer("U", bytes([92,92,110,92])) == bytes([92,110,92])
for row in read("log.jsonl"):
    if row["index"]:
        source = (Path("submissions") / row["file"]).read_bytes()
        assert sha256(source).hexdigest() == row["digest"]
for s in joined():
    assert seats()[s["seat"]] == (s["task"],s["rep"],s["mode"])
score()
"""
        result = sp.run([sys.executable, "-EBS", "-c", code], cwd=LAB,
                        capture_output=True, timeout=30, check=True)
        self.assertIn(b"all example sessions 9", result.stdout)
        self.assertIn(b"all card sessions 9", result.stdout)
