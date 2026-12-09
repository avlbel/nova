"""Acceptance tests for the bootstrap compiler. Run with Python 3.9+ on Linux/WSL."""
import json
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


class BootstrapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.work = Path(cls.tmp.name)
        for name in ("hello", "call", "loop"):
            subprocess.run([sys.executable, ROOT / "novac.py", ROOT / "examples" / (name + ".json"),
                            "-o", cls.work / name], check=True)

    def run_events(self, exe, events):
        # Parent and child share the file position. Read remaining events after exit.
        with tempfile.TemporaryFile() as source:
            source.write(events)
            source.seek(0)
            done = subprocess.run([self.work / exe], stdin=source, capture_output=True, timeout=3)
            return done.returncode, done.stdout, source.read()

    def test_hello(self):
        self.assertEqual(self.run_events("hello", b""), (0, b"Hello, world!\n", b""))

    def test_call(self):
        self.assertEqual(self.run_events("call", b"AB"), (0, b"A\n", b"B"))

    def test_loop(self):
        self.assertEqual(self.run_events("loop", b"AA\x1bB"), (0, b"A\nA\n", b"B"))

    def test_immediate_escape(self):
        self.assertEqual(self.run_events("loop", b"\x1bB"), (0, b"", b"B"))

    def test_open_empty_input_and_resume(self):
        p = subprocess.Popen([self.work / "loop"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        try:
            with selectors.DefaultSelector() as ready:
                ready.register(p.stdout, selectors.EVENT_READ)
                self.assertFalse(ready.select(0.12), "empty open input must not produce output or EOF")
                p.stdin.write(b"A")
                p.stdin.flush()
                self.assertTrue(ready.select(3))
                self.assertEqual(p.stdout.readline(), b"A\n")
                self.assertFalse(ready.select(0.12), "must wait for the next event")
            out, err = p.communicate(b"\x1b", timeout=3)
            self.assertEqual((p.returncode, out, err), (0, b"", b""))
        finally:
            p.kill()
            p.communicate()

    def test_closed_input_is_reported(self):
        done = subprocess.run([self.work / "loop"], input=b"", capture_output=True, timeout=3)
        self.assertEqual((done.returncode, done.stdout), (2, b""))
        self.assertIn(b"keyboard input closed", done.stderr)

    def reject(self, name, edit, diagnostic):
        graph = json.loads((ROOT / "examples" / (name + ".json")).read_text())
        fn = graph["functions"]["@main"]
        edit(fn)
        source = self.work / "invalid.json"
        source.write_text(json.dumps(graph))
        output = self.work / "previous-build"
        output.write_text("preserved")
        done = subprocess.run([sys.executable, ROOT / "novac.py", source, "-o", output],
                              capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(diagnostic, done.stderr)
        self.assertEqual(output.read_text(), "preserved")

    def test_diagnostic(self):
        def wrong_type(fn):
            fn["nodes"]["@name"]["inputs"]["key"] = {"text": "A"}
        self.reject("call", wrong_type, "@main/@name.key: expected Key, got Text")

    def test_missing_target(self):
        def dangling(fn):
            fn["nodes"]["@branch"]["control"]["out"]["then"] = "@missing"
        self.reject("loop", dangling, "@main/@branch.then: unknown target @missing")

    def test_read_must_precede_use(self):
        def bypass_read(fn):
            fn["entry"] = "@branch"
        self.reject("loop", bypass_read, "@read may not have executed")

    def test_cyclic_data(self):
        def cycle(fn):
            fn["nodes"]["@label"]["inputs"]["key"] = {"from": "@self.value"}
            fn["nodes"]["@self"] = {"op": "call", "callee": "@id",
                                    "inputs": {"k": {"from": "@self.value"}}}
        # A well-typed pure cycle using only built-in graph types is also possible
        # through a user-defined identity function.
        graph = json.loads((ROOT / "examples" / "loop.json").read_text())
        graph["functions"]["@id"] = {"params": {"k": "Key"}, "returns": "Key", "entry": "@exit",
            "nodes": {"@exit": {"op": "return", "inputs": {"value": {"param": "k"}}}}}
        cycle(graph["functions"]["@main"])
        f = self.work / "cycle.json"
        f.write_text(json.dumps(graph))
        done = subprocess.run([sys.executable, ROOT / "novac.py", f, "-o", self.work / "cycle"],
                              capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("cycle", done.stderr)
        self.assertIn("@self", done.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
