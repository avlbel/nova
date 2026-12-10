import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from finite_compare import counterexample
from llvm_native import load_library
from novac import read_checked_graph

ROOT = Path(__file__).resolve().parent
EXAMPLE = ROOT / "examples/privacy"
BEFORE, AFTER = EXAMPLE / "before.nova", EXAMPLE / "after.nova"


class BehaviorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def cli(self, before, after, *args, status):
        p = subprocess.run([sys.executable, ROOT / "novadiff.py", before, after, *args],
                           capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, status, (p.stdout, p.stderr))
        return json.loads(p.stdout)

    def src(self, name, source):
        path = self.work / (name + ".nova")
        path.write_text(source)
        return path

    def test_full_alphabet_and_limits(self):
        flags = ["--contract", EXAMPLE / "contract.json"]
        ok = self.cli(BEFORE, AFTER, *flags, status=0)
        self.assertEqual((ok["status"], ok["alphabet_size"], ok["transitions"]), ("verified", 96, 192))
        self.assertEqual(self.cli(BEFORE, AFTER, *flags, "--max-states", "1",
                                  status=2)["status"], "inconclusive")
        spin = self.src("spin", "fn @main() { loop {} }")
        self.assertEqual(self.cli(spin, spin, status=2)["status"], "inconclusive")
        self.assertEqual(self.cli(BEFORE, AFTER, "--keys", "[]", status=2)["status"], "error")

    def test_shortest_replay_and_masking(self):
        broken = self.src("leak", AFTER.read_text().replace('console.print_line("Скрыто")',
            'if @private == Key.Escape { console.print_line(@private.name) } else { console.print_line("Скрыто") }'))
        flags = ["--contract", EXAMPLE / "contract.json"]
        witness = self.cli(BEFORE, broken, *flags, status=1)
        self.assertEqual(witness["keys"], ["P", "Escape"])
        self.assertEqual(witness["actual"], [["audit", "Escape"], ["screen", "Escape"]])
        replay = self.cli(BEFORE, broken, *flags, "--replay", json.dumps(witness["keys"]), status=1)
        self.assertEqual(replay, witness)
        self.assertEqual(self.cli(BEFORE, broken, *flags, "--replay", '["P", "A"]',
                                  status=0)["status"], "replayed")

    def test_startup_order_and_termination(self):
        left = self.src("left", 'fn @main() {\nconsole.print_line("x")\naudit.print_line("x")\n}')
        right = self.src("right", 'fn @main() {\naudit.print_line("x")\nconsole.print_line("x")\n}')
        self.assertEqual(self.cli(left, right, status=1)["keys"], [])
        read = self.src("read", 'fn @main() { keyboard.read() }')
        done = self.src("done", 'fn @main() {}')
        self.assertTrue(self.cli(read, done, status=1)["after_exited"])

    def test_values_across_reads_and_pure_calls(self):
        template = ('fn @name(k: Key) -> Text { return k.name }\n'
                    'fn @main() {\n@first = keyboard.read()\n@last = keyboard.read()\n'
                    'audit.print_line(@name(KEY))\n}')
        left = self.src("left", template.replace("KEY", "@first"))
        right = self.src("right", template.replace("KEY", "@last"))
        r = self.cli(left, right, "--keys", '["A","B"]', status=1)
        self.assertEqual(r["keys"], ["A", "B"])
        self.assertEqual(r["expected"], [["audit", "A"]])

    def test_break_outside_loop(self):
        with self.assertRaisesRegex(ValueError, "break outside loop"):
            read_checked_graph(self.src("bad", "fn @main() { break }"))

    def native(self, backend):
        exe = self.work / "exe"
        subprocess.run([sys.executable, ROOT / "novac.py", AFTER, "--backend", backend, "-o", exe],
                       check=True, capture_output=True)
        with tempfile.TemporaryFile() as f:
            f.write(b'P\x1bPP P\x1bQ!'); f.seek(0)
            r = subprocess.run([exe], stdin=f, capture_output=True, timeout=3, check=True)
            self.assertEqual(f.read(), b'!')
        self.assertEqual(r.stdout.decode().splitlines(),
                         ["toggle", "Скрыто", "toggle", "toggle", "Скрыто", "toggle", "cancel"])
        self.assertEqual(r.stderr.decode().splitlines(), ["Escape", "Space", "Escape", "quit"])

    def test_native_c(self):
        self.native("c")

    def test_native_llvm(self):
        try:
            load_library()
        except (ValueError, OSError) as exc:
            self.skipTest(str(exc))
        self.native("llvm")

    def test_python_library_without_nova(self):
        class Switch:
            def __init__(self, buggy=False):
                self.buggy = buggy

            def start(self):
                return False, ()

            def step(self, state, key):
                if key == "P":
                    return not state, ()
                return state, (("screen", key if self.buggy or not state else "hidden"),)

        def exact(state, key, events):
            return state, events

        result = counterexample(Switch(), Switch(True), ["P", "A"], False, exact, 20)
        self.assertEqual(result["keys"], ["P", "A"])
