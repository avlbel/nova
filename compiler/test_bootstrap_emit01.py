"""Standalone emitter. Verify edges, own functions and generated programs."""

import subprocess as sp
import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from test_bootstrap_expr01 import LIB


class Emitter(TestCase):
    def test_emit(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "emit_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("own ", p.stdout)
        self.assertIn("conditions ok", p.stdout)
        self.assertIn("edges", p.stdout)
        self.assertIn("batch 1", p.stdout)

    def test_checked_return(self):
        p = sp.run(
            [
                sys.executable,
                "-S",
                LIB / "arithmetic_nested.py",
                "--count",
                "6",
                "--rows",
                "4",
            ],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("edges 7 refused 8", p.stdout)
        self.assertIn("cc ordinary 6 4", p.stdout)

    def test_checked_blocks(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "block_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("blocks ok", p.stdout)

    def test_checked_updates(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "update_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("sequential 2450", p.stdout)
        self.assertIn("updates ok", p.stdout)

    def test_checked_loops(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "loops_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("loop shapes", p.stdout)
        self.assertIn("loops ok", p.stdout)

    def test_direct_calls(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "calls_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("call boundaries ok", p.stdout)
        self.assertIn("calls ok", p.stdout)

    def test_mixed_calls(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "cycle_check.py"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("mixed calls ok", p.stdout)

    def test_string_views(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "views_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("UTF-8 boundary", p.stdout)
        self.assertIn("views ok", p.stdout)

    def test_mixed_views(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "cycle_check.py", "--views"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("mixed views ok", p.stdout)

    def test_array_readers(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "readers_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("readers ok", p.stdout)

    def test_mixed_readers(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "cycle_check.py", "--readers"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("mixed readers ok", p.stdout)

    def test_shared_arguments(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "forward_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("shared ok", p.stdout)

    def test_mixed_forward(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "cycle_check.py", "--forward"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("mixed forward ok", p.stdout)

    def test_array_stores(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "store_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("stores ok", p.stdout)

    def test_mixed_stores(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "cycle_check.py", "--stores"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("mixed stores ok", p.stdout)

    def test_array_reborrows(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "reborrow_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("reborrow ok", p.stdout)

    def test_procedures(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "procedure_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("procedures ok", p.stdout)

    def test_array_push(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "push_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("push ok", p.stdout)

    def test_mixed_push(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "cycle_check.py", "--push"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("mixed push ok", p.stdout)

    def test_snapshot_installation(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "snapshots"
            cmd = [sys.executable, "-S", LIB / "emit_host.py", folder, "--snapshots"]
            for flag in ("--places", "--guards", "--push"):
                refused = sp.run([*cmd, flag], capture_output=True, timeout=30)
                self.assertEqual(refused.returncode, 2)
                self.assertFalse(folder.exists())
            built = sp.run(cmd, capture_output=True, text=True, timeout=180)
            self.assertEqual(built.returncode, 0, built.stderr)
            entry = folder / "nova01.py"
            self.assertEqual(Path(built.stdout.strip()), entry)
            before = entry.read_bytes()
            repeated = sp.run(cmd, capture_output=True, timeout=30)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertEqual(entry.read_bytes(), before)
            doc = sp.check_output(
                [sys.executable, "-S", "-c",
                 "import snapshot_ref as r;print(next(r.directed()))"], cwd=LIB, timeout=30,
            )
            p = sp.run(
                [sys.executable, "-S", "-c", (LIB / "snapshot_child.py").read_text(), "test"],
                cwd=folder, input=doc, capture_output=True, timeout=30,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(b"facts Job Task controls 2", p.stdout)

    def test_guard_installation(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "guards"
            cmd = [sys.executable, "-S", LIB / "emit_host.py", folder, "--guards"]
            refused = sp.run([*cmd, "--places"], capture_output=True, timeout=30)
            self.assertEqual(refused.returncode, 2)
            self.assertFalse(folder.exists())
            built = sp.run(cmd, capture_output=True, text=True, timeout=180)
            self.assertEqual(built.returncode, 0, built.stderr)
            entry = folder / "nova01.py"
            self.assertEqual(Path(built.stdout.strip()), entry)
            sample = LIB.parent / "generalization/tree.nova"
            actual = []
            for script in (LIB.parent / "nova01.py", entry):
                p = sp.run([sys.executable, "-S", script, "--library", "--inspect", sample],
                           capture_output=True, timeout=30)
                self.assertEqual(p.returncode, 0, p.stderr)
                actual.append((p.stdout, p.stderr))
            self.assertEqual(*actual)

    def test_places(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "places_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("index out of range", p.stdout)
        self.assertIn("places ok", p.stdout)

    def test_complete_generator(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "compiler"
            p = sp.run(
                [sys.executable, "-S", LIB / "emit_host.py", folder, "--places"],
                text=True,
                capture_output=True,
                timeout=240,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            # The normal --places installer must use its own decoder, without
            # importing the benchmark scripts or patching the decoder source.
            self.assertEqual((folder / "materialize.py").read_bytes(),
                             (LIB / "materialize.py").read_bytes())
            code = """
import tree_adapter as adapter
assert adapter.PACKED
restore = adapter.restore
sizes = []
def observe(items, heads, stmts, nodes, literal):
    assert isinstance(nodes, bytes)
    sizes.append(len(nodes))
    return restore(items, heads, stmts, nodes, literal)
adapter.restore = observe
adapter.Parser("fn f(){return}").parse()
adapter.Parser("fn f(){a[0]=g(2-x)}").parse()
assert sizes[0] == 0 and sizes[1] > 0 and sizes[1] % 40 == 0
"""
            sp.run([sys.executable, "-S", "-c", code], cwd=folder, check=True, timeout=30)
            # Check both complete units with a fresh invocation of stage one.
            prefix = b"".join(
                (LIB / file).read_bytes()
                for file in (
                    "../runtime01.h",
                    "emit_runtime.h",
                    "arithmetic_runtime.h",
                    "views_runtime.h",
                )
            )
            parts = (
                "lexer names fields headers literals expr program bind order".split()
            )
            for name in ("parser.c", "bootstrap.c"):
                src = b"".join((LIB / (part + ".nova")).read_bytes() for part in parts)
                run = sp.run(
                    [folder / "emit"], input=src, capture_output=True, timeout=30
                )
                self.assertEqual((run.returncode, run.stderr), (0, b""))
                self.assertTrue(run.stdout)
                self.assertTrue(prefix + run.stdout == (folder / name).read_bytes())
                parts.extend(
                    "signature projection locals scalar emit arithmetic".split()
                )

            kit = Path(work) / "portable compiler"
            p = sp.run(
                ["bash", LIB / "build_b4.sh", "--seed", folder / "emit", kit],
                capture_output=True,
                timeout=240,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            wrapper = ["bash", kit / "c11.sh", "--diagnostics=json"]
            ok = sp.run(wrapper, input=src, capture_output=True, timeout=30)
            self.assertEqual((ok.returncode, ok.stderr), (0, b""))
            self.assertTrue(ok.stdout == (folder / "bootstrap.c").read_bytes())
            size = len(ok.stdout) - len(prefix)
            for limit, status in [(size, 0), (size - 1, 2)]:
                p = sp.run(
                    [*wrapper, f"--capacity={limit}"],
                    input=src,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(p.returncode, status, p.stderr)
                self.assertTrue(p.stdout == (b"" if status else ok.stdout))
            bad = sp.run(wrapper, input=b"fn f(", capture_output=True, timeout=30)
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
            self.assertIn(b'"code":"E_SYNTAX"', bad.stderr)

            for cmd, expected in (
                (["loan_exec.py", kit, "--quick"], b"2 inputs 4 runs 8 stores before trap 1"),
                (["profile_check.py", kit / "emit"], b"pairs 28"),
            ):
                p = sp.run(
                    [sys.executable, "-S", LIB / cmd[0], *cmd[1:]],
                    capture_output=True, timeout=90,
                )
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn(expected, p.stdout)

    def test_pinned_diagnostics(self):
        manifest = LIB / "diagnostic-results/loan-oracle.csv"
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            cmd = [sys.executable, "-S", LIB / "fixed_diagnostics.py"]
            run = sp.run([*cmd, folder / "base"], capture_output=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn(b"diagnostics 242 ", run.stdout)
            # Even with two conflicting arguments, only the first site is correct.
            table = manifest.read_text()
            changed = table.replace("11:21,305,306,both", "11:29,313,314,both", 1)
            self.assertNotEqual(changed, table)
            alternative = folder / "changed.csv"
            alternative.write_text(changed)
            run = sp.run(
                [*cmd, folder / "bad", "--oracle", alternative],
                capture_output=True, timeout=30,
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(b"oracle mismatch at case 25", run.stderr)

    def test_stream_installation(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "combined"
            p = sp.run(
                [sys.executable, "-S", LIB / "stream_time.py", "--install", folder],
                capture_output=True,
                text=True,
                timeout=240,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            entry = folder / "nova01.py"
            self.assertEqual(Path(p.stdout.strip()), entry)
            self.assertIn("islice(words,", (folder / "materialize.py").read_text())
            source = Path(work) / "check.nova"
            for text, expected in (
                ("fn f(a:usize)->usize{return a+1}", 0),
                ("fn f(", 1),
            ):
                source.write_text(text)
                replies = []
                for script in (LIB.parent / "nova01.py", entry):
                    p = sp.run(
                        [sys.executable, "-S", script, "--library", "--inspect",
                         "--diagnostics", "json", source],
                        capture_output=True,
                        timeout=30,
                    )
                    self.assertEqual(p.returncode, expected, p.stderr)
                    replies.append((p.stdout, p.stderr))
                self.assertEqual(*replies)

    def test_driver_diagnostics(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "driver_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("directed ok", p.stdout)

    def test_driver_borrow_sites(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "borrow_site.py"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("sites 220 ", p.stdout)
