"""The edits driver should accept only library operations and flush each reply."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).resolve().parent / "bootstrap"
CMD = [sys.executable, "-S", LIB / "edits.py"]


class Edits(TestCase):
    def invoke(self, content, status=0):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "-only file.nova"
            source.write_text("fn read()->i32{return 4}")
            p = sp.run([*CMD, "--", source.name], input=content, capture_output=True,
                       cwd=folder, timeout=30)
            self.assertEqual(p.returncode, status, p.stderr)
            self.assertEqual(p.stderr, b"")
            self.assertEqual(list(folder.iterdir()), [source])
            self.assertEqual(source.read_text(), "fn read()->i32{return 4}")
            return [json.loads(x) for x in p.stdout.splitlines()]

    def test_limit(self):
        self.assertEqual(self.invoke(b""), [])
        self.assertEqual(self.invoke(b"check\n" * 32 + b"emit-c\n"),
                         [{"status": 0, "stdout": None, "stderr": None}] * 32)

    def test_refuse_and_recover(self):
        commands = [b"", b"inspect --partial --focus -o", b"inspect --opt-ir --partial",
                    b"emit-c -o out", b"check ../sample.nova", b"\xff", b"check\x00",
                    b"check --backend llvm", b"inspect --focus read", b"emit-c --help"]
        rows = self.invoke(b"".join(s + b"\n" for s in commands) + b"inspect\r\n")
        self.assertEqual([r["status"] for r in rows], [2] * len(commands) + [0])
        self.assertIn("read", rows[-1]["stdout"])
        self.assertTrue(all(r["stderr"] and r["stdout"] is None for r in rows[:-1]))

    def test_truncation(self):
        for bad in (b"check", b"x" * 4096 + b"\ncheck\n"):
            replies = self.invoke(b"check\n" + bad, 2)
            self.assertEqual([r["status"] for r in replies], [0, 2])

    def test_round_trips(self):
        p = sp.run([sys.executable, "-S", LIB / "edits_check.py", "--smoke"],
                   text=True, capture_output=True, timeout=90)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("clone 22 cases", p.stdout)
