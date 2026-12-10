"""End-to-end checks for source-preserving graph edits."""
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from novac import GraphError, read_checked_graph
from novagraph import write_result


ROOT = Path(__file__).resolve().parent


class SourceEditTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.src = self.work / "input.nova"
        self.out = self.work / "output.nova"

    def edit(self, node, port, value, *, scope="@main", source=None, dest=None, expect=None, check=True):
        args = [sys.executable, ROOT / "novagraph.py", "set-input", source or self.src,
                "--scope", scope, "--node", node, "--port", port, "--to", json.dumps(value)]
        if (source or self.src).suffix == ".nova":
            args.extend(["--base", hashlib.sha256((source or self.src).read_bytes()).hexdigest()])
        if expect is not None:
            args.extend(["--expect", json.dumps(expect)])
        args.extend(["-o", dest] if dest is not None else ["--in-place"])
        return subprocess.run(args, capture_output=True, text=True, check=check, timeout=5)

    def test_diff_preserves_every_other_byte(self):
        original = ('\ufeff// Ёж 🦔 проверяет Key.Escape\r\nfn @main() {\r\n'
                    '\t@read = keyboard.read()\n\t@same = (@read == Key.Escape)\r\n'
                    '\t@isEsc = ((@read)  == ( Key // Key.Escape\r\n\t\t. Escape )) // конец\r\n'
                    '\tconsole.print_line("Key.Escape")\r\n}').encode()
        self.src.write_bytes(original)
        expected = original.replace(b'. Escape ))', b'. Q ))')
        options = dict(expect={"key": "Escape"})
        self.edit("@isEsc", "right", {"key": "Q"}, dest=self.out, **options)
        self.assertEqual(self.out.read_bytes(), expected)
        self.assertEqual(self.src.read_bytes(), original)
        self.src.chmod(0o640)
        self.edit("@isEsc", "right", {"key": "Q"}, **options)
        self.assertEqual(self.src.read_bytes(), expected)
        self.assertEqual(stat.S_IMODE(self.src.stat().st_mode), 0o640)

    def test_one_port_in_each_source_construct(self):
        code = ('fn @id(x: Key) -> Key { return x }\n'
                'fn @use(x: Key, y: Key) -> Key {\n'
                '\t@v = (Key.A)\n\t@w = @id( x )\n\treturn (@w)\n}\n'
                'fn @main() {\n\t@r = keyboard.read()\n\t@a = (@r == Key.Escape)\n'
                '\t@b = (@r == Key.A)\n\tif (@a) { console.print_line((@r).name) }\n}\n')
        for scope, node, port, after, old, new in (
            ("@use", "@v", "value", {"param": "y"}, "(Key.A)", "(y)"),
            ("@use", "@w", "x", {"from": "@v.value"}, "@id( x )", "@id( @v )"),
            ("@use", "@exit", "value", {"key": "B"}, "return (@w)", "return (Key.B)"),
            ("@main", "@branch", "condition", {"from": "@b.value"}, "if (@a)", "if (@b)"),
            ("@main", "@label", "key", {"key": "Q"}, "(@r).name", "(Key.Q).name"),
        ):
            with self.subTest(scope=scope, node=node):
                self.src.write_bytes(code.encode())
                before, _ = read_checked_graph(self.src)
                before["functions"][scope]["nodes"][node]["inputs"][port] = after
                self.edit(node, port, after, scope=scope)
                self.assertEqual(self.src.read_bytes(), code.replace(old, new).encode())
                self.assertEqual(read_checked_graph(self.src)[0], before)

    def test_text_escaping_and_lexical_boundary(self):
        code = 'fn @id(p: Text) -> Text { return"old" }\rfn @main() { console.print_line("old") }'
        self.src.write_bytes(code.encode())
        self.edit("@exit", "value", {"param": "p"}, scope="@id")
        expected = code.replace('return"old"', 'return(p)')
        self.assertEqual(self.src.read_bytes(), expected.encode())
        value = '"строка" // \\x\n\t'
        self.edit("@print", "text", {"text": value})
        expected = expected.replace('"old"', json.dumps(value, ensure_ascii=False))
        self.assertEqual(self.src.read_bytes(), expected.encode())

    def test_key_spelling_and_comments_between_tokens(self):
        code = ('fn @main() {\n @r = keyboard.read()\n'
                ' @same = (@r == Key // a\n   . // b\n    Escape)\n}\n')
        self.src.write_bytes(code.encode())
        self.edit("@same", "right", {"key": '"'})
        quoted = code.replace("Escape)", json.dumps('"') + ")")
        self.assertEqual(self.src.read_bytes(), quoted.encode())
        self.edit("@same", "right", {"from": "@r.value"})
        expected = code.replace("Key // a", "@r // a").replace(". // b", " // b").replace("Escape)", ")")
        self.assertEqual(self.src.read_bytes(), expected.encode())

    def test_noop_preserves_original_spelling_and_inline_nodes(self):
        code = r'fn @main() { console.print_line("\u0041") }'
        self.src.write_bytes(code.encode())
        self.edit("@print", "text", {"text": "A"})
        self.assertEqual(self.src.read_bytes(), code.encode())
        code = "fn @main() { console.print_line(keyboard.read().name) }"
        self.src.write_bytes(code.encode())
        self.edit("@print", "text", {"from": "@label.value"})
        self.assertEqual(self.src.read_bytes(), code.encode())

    def test_unrepresentable_stale_and_invalid_edits_are_atomic(self):
        code = ('fn @main() {\n @q = Key.A\n if @q == Key.A { @local = Key.B }\n'
                ' @test = @q == Key.Escape\n console.print_line(@q.name)\n}\n')
        self.src.write_bytes(code.encode())
        self.out.write_bytes(b"previous")
        cases = (("@test", "right", {"from": "@local.value"}, None, "unknown name @local"),
                 ("@print", "text", {"text": "X"}, None, "inline operation"),
                 ("@test", "right", {"key": "X"}, {"key": "Y"}, "input has changed"),
                 ("@test", "right", {"text": "X"}, None, "expected Key, got Text"))
        for node, port, value, expect, message in cases:
            for dest in (None, self.out):
                done = self.edit(node, port, value, expect=expect, dest=dest, check=False)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(message, json.loads(done.stderr)["error"])
                self.assertEqual(self.src.read_bytes(), code.encode())
                self.assertEqual(self.out.read_bytes(), b"previous")
        done = self.edit("@isEsc", "right", {"key": "Q"}, source=ROOT / "examples/loop.json",
                         dest=self.out, check=False)
        self.assertIn("original .nova input", json.loads(done.stderr)["error"])
        self.assertEqual(self.out.read_bytes(), b"previous")

    def test_commit_rejects_stale_snapshot(self):
        self.src.write_bytes(b"newer contents")
        with self.assertRaisesRegex(GraphError, "source changed"):
            write_result(self.src, b"edited", original=b"older contents")
        self.assertEqual(self.src.read_bytes(), b"newer contents")
        self.assertEqual(list(self.work.iterdir()), [self.src])

    def test_apply_saved_graph_and_repeat(self):
        original = (ROOT / "examples/loop.nova").read_bytes().replace(b"Key.Escape)", b"Key.Escape) // Escape")
        self.src.write_bytes(original)
        revised = self.work / "loop-q.json"
        self.edit("@isEsc", "right", {"key": "Q"}, dest=revised)
        args = [sys.executable, ROOT / "novagraph.py", "apply", self.src, "--graph", revised]
        done = subprocess.run([*args, "-o", self.out], capture_output=True, check=True, timeout=5)
        self.assertEqual(json.loads(done.stdout)["before"], {"key": "Escape"})
        expected = original.replace(b"Key.Escape)", b"Key.Q)")
        self.assertEqual(self.out.read_bytes(), expected)
        self.assertEqual(self.src.read_bytes(), original)
        subprocess.run([*args, "--in-place"], capture_output=True, check=True, timeout=5)
        self.assertEqual(self.src.read_bytes(), expected)
        done = subprocess.run([*args, "--in-place"], capture_output=True, check=True, timeout=5)
        self.assertEqual(json.loads(done.stdout), {"changed": False})
        self.assertEqual(self.src.read_bytes(), expected)

    def test_apply_rejects_additional_changes(self):
        self.src.write_bytes((ROOT / "examples/loop.nova").read_bytes())
        revised = self.work / "revised.json"
        self.edit("@isEsc", "right", {"key": "Q"}, dest=revised)
        graph = json.loads(revised.read_text())
        nodes = graph["functions"]["@main"]["nodes"]
        nodes["@branch"]["control"]["out"] = {"then": "@print", "else": "@exit"}
        revised.write_text(json.dumps(graph))
        self.out.write_bytes(b"previous")
        done = subprocess.run([sys.executable, ROOT / "novagraph.py", "apply", self.src,
                               "--graph", revised, "-o", self.out], capture_output=True, timeout=5)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("no other graph changes", json.loads(done.stderr)["error"])
        self.assertEqual(self.out.read_bytes(), b"previous")

    def test_concurrent_in_place_updates_do_not_lose_a_change(self):
        original = (ROOT / "examples/loop.nova").read_bytes()
        self.src.write_bytes(original)
        args = [sys.executable, ROOT / "novagraph.py", "set-input", self.src, "--node", "@isEsc",
                "--port", "right", "--expect", '{"key":"Escape"}', "--in-place", "--to"]
        results = []
        with subprocess.Popen(args + ['{"key":"X"}'], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as x:
            with subprocess.Popen(args + ['{"key":"Y"}'], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as y:
                for process in (x, y):
                    output, _ = process.communicate(timeout=5)
                    if process.returncode == 0:
                        results.append(json.loads(output)["after"]["key"])
        self.assertEqual(len(results), 1)
        self.assertEqual(self.src.read_bytes(), original.replace(b"Key.Escape", b"Key." + results[0].encode()))
