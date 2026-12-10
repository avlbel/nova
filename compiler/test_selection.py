"""Selection lifetime at the public graph CLI, including the issue #6 reproduction."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
PROGRAM = """fn @main() {
    @key = keyboard.read()
    @label = @key.name
    @confirmed = (@key == Key.Q)
    if @confirmed {
        console.print_line(@label)
    } else {
        console.print_line(@label)
    }
}
"""


class SelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "branches.nova"
        self.file.write_bytes(PROGRAM.replace("\n", "\r\n").encode())

    def cli(self, command, *args, check=True):
        return subprocess.run([sys.executable, ROOT / "novagraph.py", command, self.file, *args],
                              capture_output=True, check=check, timeout=5)

    def test_stale_branch_then_reselect(self):
        prints = json.loads(self.cli("find", "--op", "console.print_line").stdout)
        old = prints[0]
        self.assertTrue(old["generated"])
        self.assertEqual(old["base"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        edit = ["--port", "text", "--expect", '{"from":"@label.value"}', "--to", '{"text":"Принято"}']
        original = self.file.read_bytes()
        inserted = original.replace(b"    if", b"    console.print_line(@label)\r\n    if")
        self.file.write_bytes(inserted)
        for extra, code in (([], "base_required"), (["--base", old["base"]], "stale_selection")):
            failed = self.cli("set-input", "--node", old["id"], *edit, *extra, "--in-place", check=False)
            self.assertEqual(failed.returncode, 3)
            self.assertEqual(json.loads(failed.stderr)["code"], code)
            self.assertEqual(self.file.read_bytes(), inserted)

        branch = json.loads(self.cli("inspect", "--node", "@branch").stdout)
        target = branch["control"]["out"]["then"]
        self.assertNotEqual(target, old["id"])
        self.cli("set-input", "--node", target, "--base", branch["base"], *edit, "--in-place")
        before = b"if @confirmed {\r\n        console.print_line(@label)"
        expected = inserted.replace(before, before.replace(b'(@label)', '("Принято")'.encode()))
        self.assertEqual(self.file.read_bytes(), expected)
        exe = self.file.with_suffix("")
        subprocess.run([sys.executable, ROOT / "novac.py", self.file, "-o", exe], check=True, timeout=20)
        for key, expected_lines in ((b"Q", ["Q", "Принято"]), (b"A", ["A", "A"]),
                                    (b"\x1b", ["Escape", "Escape"])):
            with tempfile.TemporaryFile() as stream:
                stream.write(key + b"B")
                stream.seek(0)
                run = subprocess.run([exe], stdin=stream, capture_output=True, check=True, timeout=3)
                self.assertEqual(run.stdout.decode().splitlines(), expected_lines)
                self.assertEqual(stream.read(), b"B")

    def test_comment_change_invalidates_generated_insert_target_and_preserves_output(self):
        node = json.loads(self.cli("inspect", "--node", "@print").stdout)
        source = self.file.read_bytes() + b"// added after selection\r\n"
        self.file.write_bytes(source)
        for suffix in ("nova", "json"):
            out = self.file.with_name("out." + suffix)
            out.write_bytes(b"existing output")
            for extra, code in (([], "base_required"), (["--base", node["base"]], "stale_selection")):
                failed = self.cli("insert-before", "--node", node["id"], "--id", "@note",
                                  "--print", "hello", *extra, "-o", out, check=False)
                self.assertEqual(failed.returncode, 3)
                self.assertEqual(json.loads(failed.stderr)["code"], code)
                self.assertEqual(out.read_bytes(), b"existing output")
                self.assertEqual(self.file.read_bytes(), source)

    def test_explicit_print_named_like_a_generated_id(self):
        self.file.write_text('fn @main() { @print: console.print_line("old") }')
        card = json.loads(self.cli("inspect", "--node", "@print").stdout)
        self.assertFalse(card["generated"])
        self.file.write_text('// comment\n' + self.file.read_text())
        self.cli("set-input", "--node", "@print", "--port", "text", "--expect", '{"text":"old"}',
                 "--to", '{"text":"new"}', "--in-place")
        self.assertIn('// comment\nfn @main() { @print: console.print_line("new") }', self.file.read_text())
