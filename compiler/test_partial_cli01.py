"""CLI contract for explicit partial inspection, including errors and output files."""

import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

from impact.samples import examples


CLI = Path(__file__).with_name("nova01.py")
GOOD, BAD = examples()["unknown"]


class PartialCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "input.nova"
        self.output = self.root / "report"
        self.output.write_bytes(b"keep")

    def invoke(self, src, *flags, rc=0):
        self.src.write_text(src)
        p = sp.run(
            [sys.executable, "-S", CLI, self.src, *flags],
            capture_output=True,
            env=dict(os.environ, PATH=""),
            cwd=self.root,
            timeout=10,
        )
        self.assertEqual(p.returncode, rc, p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)
        self.assertEqual(self.output.read_bytes(), b"keep")
        self.assertEqual(self.src.read_text(), src)
        return p

    def test_partial(self):
        for diagnostic in ("--diagnostics=json", "--diagnostics=text"):
            flags = ("--library", "--inspect", diagnostic)
            old = self.invoke(BAD, *flags, rc=1)
            self.assertFalse(old.stdout)
            p = self.invoke(BAD, *flags, "--partial", rc=1)
            self.assertEqual(p.stderr, old.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["status"], "unknown")
            self.assertEqual(set(data["checked"]), {"stable"})
            self.assertEqual(set(data["unknown"]), {"leaf", "relay", "top"})
            self.assertEqual(data["unknown"]["leaf"]["site"], "3:12")

    def test_complete(self):
        for src, options in (
            (GOOD, ["--library"]),
            ("fn main()->i32 { return 0 }", []),
            (examples()["layout"][0], ["--library", "--no-compact"]),
        ):
            p = self.invoke(src, *options, "--inspect", "--partial")
            self.assertFalse(p.stderr)
            report = json.loads(p.stdout)
            self.assertEqual(report["status"], "complete")
            self.assertEqual(report["unknown"], {})
            self.assertEqual(
                report["checked"],
                json.loads(self.invoke(src, *options, "--inspect").stdout),
            )

    def test_no_invented_answer(self):
        for src in (
            "fn bad(",
            "fn bad()->i32 { return true }",
            BAD + "fn bad()->i32 {return true}",
        ):
            flags = ["--library", "--inspect", "--diagnostics=json"]
            p = self.invoke(src, *flags, "--partial", rc=1)
            self.assertFalse(p.stdout)
            self.assertEqual(p.stderr, self.invoke(src, *flags, rc=1).stderr)

    def test_invalid_requests(self):
        for flags in (
            ["--check"],
            ["--inspect", "--opt-ir"],
            ["--inspect", "--opt-ranges"],
            ["--inspect", "--backend", "llvm"],
            ["--inspect", "--store-layout"],
            ["--inspect", "-o", self.output],
            ["--inspect", "-o", self.src],
            [],
        ):
            self.assertFalse(
                self.invoke(BAD, "--library", "--partial", *flags, rc=2).stdout
            )

    def test_focus(self):
        for text, rc in ((GOOD, 0), (BAD, 1)):
            flags = ("--library", "--inspect", "--partial", "--diagnostics=json")
            full = self.invoke(text, *flags, rc=rc)
            for name in ("stable", "leaf", "top"):
                response = self.invoke(text, *flags, "--focus", name, rc=rc)
                self.assertEqual(full.stderr, response.stderr)
                data = json.loads(response.stdout)
                self.assertEqual(data["focus"], name)
                self.assertEqual(data["status"], "unknown" if rc else "complete")
                self.assertEqual(data["sha256"], json.loads(full.stdout)["sha256"])
                if not rc or name == "stable":
                    self.assertFalse(data["unknown"])
                    self.assertEqual(
                        data["checked"],
                        {name: json.loads(full.stdout)["checked"][name]},
                    )
                else:
                    self.assertFalse(data["checked"])
                    path = {"leaf"} if name == "leaf" else {"leaf", "relay", "top"}
                    self.assertEqual(set(data["unknown"]), path)
                self.assertEqual(response.stdout.count(b"\n"), 1)

    def test_focus_errors(self):
        flags = ("--library", "--inspect", "--partial")
        for extra in (
            ("--focus", ""),
            ("--focus", "missing"),
            ("--focus", "leaf", "--focus", "top"),
        ):
            self.assertFalse(self.invoke(GOOD, *flags, *extra, rc=2).stdout)
        self.assertFalse(self.invoke(GOOD, *flags[:-1], "--focus", "leaf", rc=2).stdout)
        for text in (BAD, BAD + "fn broken() -> i32 { return true }", "fn invalid("):
            old = self.invoke(text, *flags, rc=1)
            new = self.invoke(text, *flags, "--focus", "missing", rc=1)
            self.assertEqual(new.stderr, old.stderr)
            self.assertFalse(new.stdout)
