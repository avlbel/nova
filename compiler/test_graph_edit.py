import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from llvm_native import load_library


ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"


class GraphEditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.output = self.work / "edited.json"

    def tool(self, *args, check=True):
        return subprocess.run([sys.executable, ROOT / "novagraph.py", *args], capture_output=True,
                              text=True, check=check, timeout=10)

    def change_exit(self, *extra, source=None, output=None, replacement='{"key":"Q"}', check=True):
        return self.tool("set-input", source or EXAMPLES / "loop.nova", "--node", "@isEsc",
                         "--port", "right", "--to", replacement, "-o", output or self.output,
                         *extra, check=check)

    def inspect(self, source, node, *args):
        return json.loads(self.tool("inspect", source, "--node", node, *args).stdout)

    def test_find_and_inspect(self):
        for source in (EXAMPLES / "loop.nova", EXAMPLES / "loop.json"):
            matches = json.loads(self.tool("find", source, "--op", "eq").stdout)
            expected = {"scope": "@main", "id": "@isEsc", "op": "eq"}
            if source.suffix == ".nova":
                expected.update(base=hashlib.sha256(source.read_bytes()).hexdigest(), generated=False)
            self.assertEqual(matches, [expected])
            self.assertEqual(json.loads(self.tool("find", source, "--op", "call").stdout), [])
            eq = self.inspect(source, matches[0]["id"])
            self.assertEqual(eq["inputs"]["right"], {"type": "Key", "key": "Escape"})
            self.assertEqual(eq["outputs"]["value"], {"type": "Bool", "used_by": ["@branch.condition"]})
            self.assertEqual(eq["effects"], [])
            self.assertIsNone(eq["control"])
            read = self.inspect(source, "@read")
            self.assertEqual(read["effects"], ["keyboard.read"])
            self.assertEqual(read["control"], {"in": ["$entry.next", "@print.next"], "out": {"next": "@branch"}})
            self.assertEqual(self.inspect(source, "@exit")["control"], {"in": ["@branch.then"], "out": {}})
        call = self.inspect(EXAMPLES / "call.nova", "@name")
        self.assertEqual(call["callee"], "@key_name")
        label = self.inspect(EXAMPLES / "call.nova", "@label", "--scope", "@key_name")
        self.assertEqual(label["inputs"]["key"], {"type": "Key", "param": "key"})

    def test_change_one_binding_and_recompute_reverse_edges(self):
        expected = json.loads((EXAMPLES / "loop.json").read_text())
        expected["functions"]["@main"]["nodes"]["@isEsc"]["inputs"]["right"] = {"key": "Q"}
        for ext in ("nova", "json"):
            source = EXAMPLES / ("loop." + ext)
            original = source.read_bytes()
            receipt = json.loads(self.change_exit("--expect", '{"key":"Escape"}', source=source).stdout)
            self.assertEqual(receipt["before"], {"key": "Escape"})
            self.assertEqual(receipt["after"], {"key": "Q"})
            self.assertEqual(json.loads(self.output.read_text()), expected)
            self.assertEqual(source.read_bytes(), original)
        self.change_exit(replacement='{"from":"@read.value"}')
        read = self.inspect(self.output, "@read")
        self.assertEqual(read["outputs"]["value"]["used_by"], ["@isEsc.left", "@isEsc.right", "@label.key"])

    def test_rejected_edits_preserve_output(self):
        self.change_exit()
        before = self.output.read_bytes()
        cases = [(self.change_exit("--expect", '{"key":"Z"}', check=False), "input has changed"),
                 (self.change_exit(replacement='{"text":"Q"}', check=False), "expected Key, got Text"),
                 (self.change_exit(replacement='{"from":"@missing.value"}', check=False), "unknown data output"),
                 (self.change_exit(replacement='{"key":"A","key":"B"}', check=False), "duplicate JSON field"),
                 (self.change_exit(source=self.output, check=False), "output would overwrite input")]
        for result, message in cases:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, json.loads(result.stderr)["error"])
        self.assertEqual(self.output.read_bytes(), before)

    def assert_native_loop(self, backend):
        self.change_exit()
        source_edit = self.work / "edited.nova"
        self.change_exit(output=source_edit)
        for source, expected_stdout, expected_tail in (
            (EXAMPLES / "loop.nova", b"A\n", b"QB"),
            (self.output, b"A\nEscape\n", b"B"),
            (source_edit, b"A\nEscape\n", b"B"),
        ):
            exe = self.work / "program"
            subprocess.run([sys.executable, ROOT / "novac.py", source, "--backend", backend, "-o", exe],
                           check=True, capture_output=True, timeout=20)
            with tempfile.TemporaryFile() as f:
                f.write(b"A\x1bQB")
                f.seek(0)
                done = subprocess.run([exe], stdin=f, capture_output=True, timeout=3, check=True)
                self.assertEqual((done.stdout, done.stderr, f.read()), (expected_stdout, b"", expected_tail))

    def test_native_loop_c(self):
        self.assert_native_loop("c")

    def test_native_loop_llvm(self):
        try:
            load_library()
        except (OSError, ValueError) as error:
            self.skipTest(str(error))
        self.assert_native_loop("llvm")
