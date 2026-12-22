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
    def test_unit_counter(self):
        old = command(*ARGS, "--emit-c", COUNT)
        new = command(*ARGS, "--ir-count", "--emit-c", COUNT)
        self.assertEqual(new.returncode, 0, new.stderr)
        self.assertEqual(old.returncode, 0, old.stderr)
        guard = 'overflow","20:17"'
        self.assertEqual(old.stdout.count(guard), 2)
        self.assertEqual(new.stdout.count(guard), 1)
        line = next(s for s in old.stdout.splitlines() if guard in s)
        self.assertEqual(new.stdout, old.stdout.replace(line, "", 1))
        self.assertIn(guard, new.stdout.split("} else {")[-1])
        for extra in ((), ("--ir-count",)):
            result = command(*ARGS, *extra, "--inspect", COUNT)
            row = json.loads(result.stdout)["work"]["ir"]
            self.assertEqual(
                row["fusion"].get("count_site"), "20:17" if extra else None
            )
            self.assertFalse(row.get("count_sites"))
        self.assertEqual(
            optimize(SRC)[0].build(True), optimize(SRC, prove_count=True)[0].build(True)
        )

    def test_count_rejections(self):
        for text in (
            WIDE.read_text(),
            SRC.replace("total + 1", "total + 2"),
            SRC.replace("total + 1", "1 + total"),
            SRC.replace("total: usize = 0", "total: usize = 1"),
            SRC.replace(
                "total = total + 1", "total = total + 1\n        total = total + 1"
            ),
            SRC.replace("var total", "var other: usize = 0\n    var total"),
        ):
            with self.subTest(text=text):
                old = optimize(text, select=True)[0]
                out = optimize(text, select=True, prove_count=True)[0]
                self.assertTrue(out.trace["work"]["fused"])
                self.assertNotIn("count_site", out.trace["work"]["selection"])
                self.assertEqual(out.build(True), old.build(True))

    def test_count_by_binding(self):
        alt = (
            SRC[SRC.index("fn work") :]
            .replace("work", "other")
            .replace("total", "hits")
        )
        src = SRC.replace("total + 1", "total + 2") + alt
        out = optimize(src, select=True, prove_count=True, prove_sum=True)[0]
        self.assertNotIn("count_site", out.trace["work"]["selection"])
        site = out.trace["other"]["selection"]["count_site"]
        self.assertIn("hits = hits + 1", src.splitlines()[int(site.split(":")[0]) - 1])
        self.assertEqual(out.build(True).count(f'overflow","{site}"'), 1)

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
