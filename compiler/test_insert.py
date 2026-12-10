import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from llvm_native import load_library
from novac import read_checked_graph


ROOT = Path(__file__).resolve().parent


class InsertTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.src = self.work / "loop.nova"
        self.src.write_bytes((ROOT / "examples/loop.nova").read_bytes().replace(b"Key.Escape", b"Key.Q"))

    def cli(self, *args, check=True):
        return subprocess.run([sys.executable, ROOT / "novagraph.py", *args], capture_output=True,
                              check=check, text=True, timeout=5)

    def insert(self, *, target="@exit", name="@goodbye", dest=None, source=None, check=True):
        output = ["-o", dest] if dest else ["--in-place"]
        base = hashlib.sha256((source or self.src).read_bytes()).hexdigest()
        return self.cli("insert-before", source or self.src, "--base", base, "--node", target, "--id", name,
                        "--print", "Выход", *output, check=check)

    def test_only_selected_branch_changes_and_retry_is_a_noop(self):
        code = self.src.read_bytes().replace(b"            return", b"\t\t// keep with return\n\t\treturn")
        code = b"\xef\xbb\xbf" + code.replace(b"\n", b"\r\n")
        self.src.write_bytes(code)
        original_graph, _ = read_checked_graph(self.src)
        self.insert()
        line = '\t\t@goodbye: console.print_line("Выход")\r\n'.encode()
        expected = code.replace(b"\t\t// keep", line + b"\t\t// keep")
        self.assertEqual(self.src.read_bytes(), expected)
        nodes = original_graph["functions"]["@main"]["nodes"]
        nodes["@goodbye"] = {"op": "console.print_line", "inputs": {"text": {"text": "Выход"}},
                             "control": {"out": {"next": "@exit"}}}
        nodes["@branch"]["control"]["out"]["then"] = "@goodbye"
        self.assertEqual(read_checked_graph(self.src)[0], original_graph)
        self.assertFalse(json.loads(self.insert().stdout)["changed"])
        self.assertEqual(self.src.read_bytes(), expected)

    def test_json_export_apply_and_additional_change_rejected(self):
        revised = self.work / "graph.json"
        self.insert(dest=revised)
        result = self.work / "result.nova"
        self.cli("apply", self.src, "--graph", revised, "-o", result)
        self.assertEqual(result.read_bytes(), (ROOT / "examples/loop-q-exit.nova").read_bytes())
        self.assertEqual(read_checked_graph(result)[0], read_checked_graph(revised)[0])
        graph = json.loads(revised.read_text())
        graph["functions"]["@main"]["nodes"]["@isEsc"]["inputs"]["right"] = {"key": "X"}
        revised.write_text(json.dumps(graph))
        before = self.src.read_bytes()
        failed = self.cli("apply", self.src, "--graph", revised, "--in-place", check=False)
        self.assertIn("additional graph changes", json.loads(failed.stderr)["error"])
        self.assertEqual(self.src.read_bytes(), before)

    def test_entry_backedge_and_common_exit(self):
        self.insert(target="@read")
        fn = read_checked_graph(self.src)[0]["functions"]["@main"]
        self.assertEqual(fn["entry"], "@goodbye")
        self.assertEqual(fn["nodes"]["@print"]["control"]["out"]["next"], "@goodbye")
        self.assertEqual(fn["nodes"]["@goodbye"]["control"]["out"]["next"], "@read")
        self.src.write_text('fn @main() {\n if Key.A == Key.Q { console.print_line("yes") }\n'
                            ' else { console.print_line("no") }\n}\n')
        self.insert()
        fn = read_checked_graph(self.src)[0]["functions"]["@main"]
        for nid in ("@print", "@print2"):
            self.assertEqual(fn["nodes"][nid]["control"]["out"]["next"], "@goodbye")

    def test_implicit_return_inline_and_empty_functions(self):
        for code in ("fn @main() {}", 'fn @main() { console.print_line("start") }',
                     "fn @main() {\n}\n", "fn @main() { if Key.A == Key.Q { return } }"):
            with self.subTest(code=code):
                self.src.write_text(code)
                self.insert()
                self.assertIn("@goodbye", read_checked_graph(self.src)[0]["functions"]["@main"]["nodes"])

    def test_collision_pure_target_and_order_of_nested_effects(self):
        before = self.src.read_bytes()
        for args, message in (({"name": "@print"}, "already in use"),
                              ({"target": "@isEsc"}, "must accept control")):
            failed = self.insert(check=False, **args)
            self.assertIn(message, json.loads(failed.stderr)["error"])
            self.assertEqual(self.src.read_bytes(), before)
        code = b"fn @main() { console.print_line(keyboard.read().name) }"
        self.src.write_bytes(code)
        failed = self.insert(target="@print", check=False)
        self.assertIn("order of operations", json.loads(failed.stderr)["error"])
        self.assertEqual(self.src.read_bytes(), code)

    def native(self, backend):
        self.insert()
        exe = self.work / "loop"
        subprocess.run([sys.executable, ROOT / "novac.py", self.src, "--backend", backend, "-o", exe],
                       capture_output=True, check=True, timeout=20)
        for events, lines in ((b"A\x1bQB", ["A", "Escape", "Выход"]), (b"QB", ["Выход"])):
            with tempfile.TemporaryFile() as queue:
                queue.write(events)
                queue.seek(0)
                p = subprocess.run([exe], stdin=queue, capture_output=True, timeout=3, check=True)
                self.assertEqual((p.stdout.decode(), p.stderr, queue.read()), ("\n".join(lines) + "\n", b"", b"B"))

    def test_native_c(self):
        self.native("c")

    def test_native_llvm(self):
        try:
            load_library()
        except (OSError, ValueError) as error:
            self.skipTest(str(error))
        self.native("llvm")
