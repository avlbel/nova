"""Source frontend checks using the same CLI and runtime as JSON programs."""
import json
import selectors
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class TextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def compile(self, source, output, *flags, check=True):
        return subprocess.run([sys.executable, ROOT / "novac.py", source, *flags, "-o", output],
                              capture_output=True, check=check, text=True, timeout=8)

    def source(self, code):
        path = self.dir / "sample.nova"
        path.write_text(code, encoding="utf-8")
        return path

    def run_keys(self, exe, data):
        with tempfile.TemporaryFile() as f:
            f.write(data)
            f.seek(0)
            p = subprocess.run([exe], stdin=f, capture_output=True, check=True, timeout=3)
            return p.stdout, f.read()

    def test_reference_graphs_and_native_programs(self):
        cases = {"hello": (b"", b"Hello, world!\n", b""),
                 "call": (b"AB", b"A\n", b"B"), "loop": (b"AA\x1bB", b"A\nA\n", b"B")}
        generated = self.dir / "out.json"
        for name, (data, expected, rest) in cases.items():
            with self.subTest(name=name):
                source = ROOT / "examples" / (name + ".nova")
                reference = source.with_suffix(".json")
                self.compile(source, generated, "--emit-graph")
                self.assertEqual(json.loads(generated.read_text()), json.loads(reference.read_text()))
                for path in (source, generated, reference):
                    exe = self.dir / "example"
                    self.compile(path, exe)
                    self.assertEqual(self.run_keys(exe, data), (expected, rest))

    def test_waits_and_resumes_in_native_loop(self):
        exe = self.dir / "loop"
        self.compile(ROOT / "examples" / "loop.nova", exe)
        with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                with selectors.DefaultSelector() as ready:
                    ready.register(proc.stdout, selectors.EVENT_READ)
                    self.assertFalse(ready.select(0.10))
                    proc.stdin.write(b"A")
                    proc.stdin.flush()
                    self.assertTrue(ready.select(3))
                    self.assertEqual(proc.stdout.readline(), b"A\n")
                    self.assertFalse(ready.select(0.10))
                out, _ = proc.communicate(b"\x1b", timeout=3)
                self.assertEqual((proc.returncode, out), (0, b""))
            finally:
                proc.kill()

    def test_forward_calls_nested_effects_and_branches(self):
        src = self.source('''fn @main() {
    @result = @first(keyboard.read(), keyboard.read())
    if @result == Key.A {
        if @result == Key.B { return }
        console.print_line(@result.name)
    }
    else {
        console.print_line("другая клавиша")
    }
    console.print_line("done")
}
fn @first(first: Key, second: Key) -> Key { return first }
''')
        exe = self.dir / "program"
        self.compile(src, exe)
        self.assertEqual(self.run_keys(exe, b"ABC"), (b"A\ndone\n", b"C"))
        self.assertEqual(self.run_keys(exe, b"BAC"), ("другая клавиша\ndone\n".encode(), b"C"))

    def test_indentation_comments_and_parenthesized_newlines(self):
        src = self.source('fn @main() {\r\n\t@print = "a // b"  // comment\r\n'
                          'console.print_line(\r\n@print\r\n)\r\n}\r\n')
        exe = self.dir / "output"
        self.compile(src, exe)
        self.assertEqual(self.run_keys(exe, b""), (b"a // b\n", b""))

    def test_named_alias_and_empty_loop_graph(self):
        src = self.source('fn @main() {\n@print = "X"\n@copy = @print\n'
                          'console.print_line(@copy)\nloop {}\n}\n')
        graph = self.dir / "g.json"
        self.compile(src, graph, "--emit-graph")
        nodes = json.loads(graph.read_text())["functions"]["@main"]["nodes"]
        self.assertEqual(nodes["@copy"]["inputs"]["value"], {"from": "@print.value"})
        repeat = next(k for k, v in nodes.items() if v["op"] == "jump")
        self.assertEqual(nodes[repeat]["control"]["out"]["next"], repeat)
        self.compile(graph, self.dir / "native")

    def test_errors_with_locations_and_preserved_output(self):
        cases = [
            ('fn @main() {\nconsole.print_line("a") console.print_line("b")\n}', "expected", 2),
            ('fn @main() {\nconsole.print_line(@typo)\n}', "unknown name @typo", 2),
            ('fn @main() {\n@a = "x"\n@a = "y"\n}', "duplicate node @a", 3),
            ('fn @main() {\nif Key.A == Key.A { @inside = "y" }\nconsole.print_line(@inside)\n}',
             "unknown name @inside", 3),
            ('fn @main() {\n@key = keyboard.read()\nconsole.print_line(\n@key\n)\n}',
             "@main/@print.text: expected Text, got Key", 3),
            ('fn @main() {\nconsole.print_line("x"\n}', "unclosed", 2),
            ('fn @main() {\nreturn\nconsole.print_line("never")\n}', "unreachable statement", 3),
            ('fn @main() {\nconsole.print_line()\n}', "expected 1 arguments", 2),
        ]
        out = self.dir / "output"
        out.write_text("previous result")
        for code, message, line in cases:
            with self.subTest(message=message):
                done = self.compile(self.source(code), out, "--emit-graph", check=False)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(f"sample.nova:{line}:", done.stderr)
                self.assertIn(message, done.stderr)
                self.assertEqual(out.read_text(), "previous result")


if __name__ == "__main__":
    unittest.main(verbosity=2)
