"""Public selection mode. Preserve ordinary C, diagnostics and the input contract."""

import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from ir01 import IR, optimize
from test_integration01 import BIND, command

HERE = Path(__file__).parent / "versus_c/llvm01"
WIDE = HERE / "selected.nova"
COUNT = HERE / "select_count.nova"
SRC = COUNT.read_text()
ARGS = ("--library", "--opt-ir", "--ir-fusion", "select")


class Selection(TestCase):
    def test_choice(self):
        for file, num in ((COUNT, 1), (WIDE, 5)):
            result = command(*ARGS, "--inspect", file)
            self.assertEqual(result.returncode, 0, result.stderr)
            row = json.loads(result.stdout)["work"]
            report = row["ir"]["fusion"]
            self.assertTrue(report["applied"])
            self.assertEqual(report["mode"], "select")
            self.assertEqual(report["accumulators"], num)
            self.assertEqual(report["guard"], "max(len-1,0) <= free")
            self.assertTrue(row["may_trap"])
            self.assertFalse(row["writes"])
            self.assertEqual(len(row["placement"]), 1)
            original = command("--library", "--opt-ir", "--emit-c", file)
            selected = command(*ARGS, "--emit-c", file)
            self.assertNotIn("nova_select_n", original.stdout)
            self.assertIn("nova_select_n", selected.stdout)
            self.assertIn("resize_frame(v_", selected.stdout)

    def test_same_checks(self):
        plain = optimize(SRC)[0]
        for opts in (
            {},
            {"prove_count": True, "prove_sum": True},
            {"pack": False, "compact": True},
        ):
            candidate = optimize(SRC, select=True, **opts)[0]
            self.assertEqual(plain.info, candidate.info)
            self.assertTrue(candidate.trace["work"]["fused"])

    def test_single_graph_and_store(self):
        made = []
        old = IR.__init__

        def capture(graph, base, name):
            made.append(name)
            old(graph, base, name)

        with patch.object(IR, "__init__", capture):
            compiler, graphs = optimize(BIND + "\n" + SRC, compact=True, select=True)
        self.assertCountEqual(made, list(graphs))
        self.assertTrue(compiler.trace["work"]["fused"])
        self.assertTrue(any(r.get("deferred") for r in compiler.trace.values()))

    def test_closed_shape(self):
        for before, after in (
            ("&Array", "&mut Array"),
            ("changes.push(current)", "changes.push(events[pos+1])"),
            ("total + 1", "total + cursor"),
            ("total + 1", "total + changes.len"),
            ("total + 1", "total + events.len"),
            ("pos + 1 <", "pos + 2 <"),
            ("pos + 1].id", "pos + 2].id"),
            ("current.id !=", "current.id + 1 !="),
            ("return total", "return changes.len"),
            ("return total", "return cursor"),
            ("changes[cursor]", "changes[0]"),
            ("var total: usize = 0", "var total: usize = changes.len"),
        ):
            with self.subTest(after=after):
                text = SRC.replace(before, after)
                self.assertNotEqual(text, SRC)
                old = optimize(text)[0]
                out = optimize(text, select=True)[0]
                self.assertFalse(out.trace["work"]["fused"])
                self.assertTrue(out.trace["work"]["selection"]["reason"])
                self.assertEqual(old.build(True), out.build(True))

    def test_unrelated(self):
        file = HERE.parents[1] / "examples/v01/choose.nova"
        out = command(*ARGS, "--inspect", file)
        row = json.loads(out.stdout)["choose"]["ir"]["fusion"]
        self.assertFalse(row["applied"])
        self.assertTrue(row["reason"])

    def test_incompatible(self):
        for opts in (
            dict(stream=True),
            dict(project=True),
            dict(eliminate=False),
            dict(reserve="view"),
            dict(fuse_lookup=True),
            dict(split_frame=True),
        ):
            with self.assertRaises(ValueError):
                optimize(SRC, select=True, **opts)
        for opts in (
            ("--ir-fusion", "project"),
            ("--ir-split",),
            ("--ir-reserve", "plain"),
            ("--no-ir-eliminate",),
            ("--backend", "llvm"),
        ):
            result = command(*ARGS, *opts, "--inspect", COUNT)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
