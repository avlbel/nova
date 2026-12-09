import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import unittest

from llvm_native import load_library

ROOT = Path(__file__).resolve().parent


class LLVMTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def compile(self, source, out, *options, **kwargs):
        return subprocess.run([sys.executable, ROOT / "novac.py", source, *options, "-o", out],
                              capture_output=True, text=True, timeout=20, **kwargs)

    def native_available(self):
        try:
            load_library()
        except (OSError, ValueError) as e:
            self.skipTest(str(e))

    def run_case(self, executable, data):
        with tempfile.TemporaryFile() as f:
            f.write(data)
            f.seek(0)
            p = subprocess.run([executable], stdin=f, capture_output=True, timeout=3)
            return p.returncode, p.stdout, p.stderr, f.read()

    def test_ir_export_without_llvm_or_cc(self):
        ir = self.work / "loop.ll"
        env = dict(os.environ, PATH="", NOVA_LLVM_LIB="/missing/libLLVM")
        self.compile(ROOT / "examples/loop.nova", ir, "--emit-llvm", env=env, check=True)
        code = ir.read_text()
        for instruction in ("icmp eq i32", "br i1", "call i32 @nova_rt_read_key()", "define i32 @main()"):
            self.assertIn(instruction, code)

    def test_three_programs_on_both_inputs_and_backends(self):
        self.native_available()
        for name, data, output, remainder in (
            ("hello", b"XY", b"Hello, world!\n", b"XY"),
            ("call", b"AB", b"A\n", b"B"),
            ("loop", b"AA\x1bB", b"A\nA\n", b"B"),
        ):
            for suffix in ("nova", "json"):
                for backend in ("llvm", "c"):
                    with self.subTest(name=name, suffix=suffix, backend=backend):
                        src = ROOT / "examples" / f"{name}.{suffix}"
                        exe = self.work / "program"
                        self.compile(src, exe, "--backend", backend, check=True)
                        self.assertEqual(self.run_case(exe, data), (0, output, b"", remainder))

    def test_open_input_waits_returns_and_does_not_read_ahead(self):
        self.native_available()
        exe = self.work / "loop"
        self.compile(ROOT / "examples/loop.nova", exe, "--backend", "llvm", check=True)
        self.assertEqual(self.run_case(exe, b"\x1bZ"), (0, b"", b"", b"Z"))
        self.assertEqual(self.run_case(exe, b""), (2, b"", b"Nova: keyboard input closed\n", b""))
        with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
            try:
                p.stdin.write(b"X")
                p.stdin.flush()
                with selectors.DefaultSelector() as ready:
                    ready.register(p.stdout, selectors.EVENT_READ)
                    self.assertTrue(ready.select(3))
                    self.assertEqual(p.stdout.readline(), b"X\n")
                    self.assertFalse(ready.select(0.1))
                self.assertEqual(p.communicate(b"\x1b", timeout=3)[0], b"")
                self.assertEqual(p.returncode, 0)
            finally:
                p.kill()

    def test_typed_calls_literals_aliases_and_unconditional_backedge(self):
        self.native_available()
        src = self.work / "program.nova"
        src.write_text('''fn @choose_key(second: Key, first: Key) -> Key { return first }
fn @same(x: Key, y: Key) -> Bool { return x == y }
fn @copy(s: Text) -> Text { return s }
fn @main() {
    @x = @choose_key(keyboard.read(), keyboard.read())
    @t = "Привет // \\"Nova\\""
    @alias = @t
    if @same(@x, Key.A) { console.print_line(@copy(@alias)) }
    else { console.print_line(@x.name) }
    if @x == Key.Escape { loop {} }
}
''', encoding="utf-8")
        for backend in ("c", "llvm"):
            exe = self.work / backend
            self.compile(src, exe, "--backend", backend, check=True)
            self.assertEqual(self.run_case(exe, b"BAX"), (0, 'Привет // "Nova"\n'.encode(), b"", b"X"))
            self.assertEqual(self.run_case(exe, b"ABX"), (0, b"B\n", b"", b"X"))

    def test_failed_build_keeps_previous_output(self):
        src = self.work / "bad.json"
        graph = json.loads((ROOT / "examples/loop.json").read_text())
        graph["functions"]["@main"]["nodes"]["@branch"]["inputs"]["condition"] = {"key": "A"}
        src.write_text(json.dumps(graph))
        exe = self.work / "output"
        exe.write_bytes(b"previous")
        done = self.compile(src, exe, "--backend", "llvm")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("@main/@branch.condition: expected Bool, got Key", done.stderr)
        self.assertEqual(exe.read_bytes(), b"previous")


if __name__ == "__main__":
    unittest.main(verbosity=2)
