"""Cross the Store and structured-IR modes through Python and the Nova CLI."""

import json
import re
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

from ir01 import optimize
from nova01 import Compiler, Error
from test_compact01 import LOOP
from test_effects01 import trapped
from test_native01 import execute
from test_propagate01 import PROBE, SOURCE, report_call

ROOT = Path(__file__).parent
BIND = (ROOT / "queue/entity/access/bind1.nova").read_text()
MIXED = BIND + "\n" + SOURCE


def local_names(body):
    # The temporary counter is global to the translation unit. Emitting
    # a preceding Store fallback can shift all the following numbers.
    names = {}
    return re.sub(r"\bt\d+\b", lambda m: names.setdefault(m[0], f"t{len(names)}"), body)


def compile_module(text, compact, ir):
    if ir:
        return optimize(text, compact=compact)[0]
    c = Compiler(text, compact=compact)
    c.build(True)
    return c


def command(*args):
    return sp.run(
        [sys.executable, ROOT / "nova01.py", *args], capture_output=True, text=True, timeout=20
    )


class Integration(unittest.TestCase):
    def test_live_names_cover_current_row_suffix_and_backedge(self):
        template = """struct S { x: i32 }
fn f(test: bool) -> i32 {
    var a = Array<S>()
    a.push(S { x: 7 })
    let r = &a[0]
    BODY
    return 0
}"""
        for body, site in [
            ("a[0].x = r.x", "6:5"),
            ("while test {\n let x = r.x\n if test { a.remove(0) }\n}", "8:12"),
            ("if test { a.remove(0) }\nlet x = r.x", "6:15"),
            ("if test { let x = r.x }\na.remove(0)", None),
        ]:
            for ir in (False, True):
                text = template.replace("BODY", body)
                if site:
                    with self.assertRaises(Error) as err:
                        compile_module(text, True, ir)
                    self.assertEqual((err.exception.code, err.exception.pos), ("E_BORROW", site))
                else:
                    compile_module(text, True, ir)

    def test_one_parse_and_one_store_selection(self):
        # Observe the parser selected by Compiler, including private B3 builds.
        from compiler01 import Parser
        from compact01 import plan_store

        with (
            patch.object(Parser, "parse", autospec=True, side_effect=Parser.parse) as parse,
            patch("compiler01.plan_store", wraps=plan_store) as choose,
        ):
            c, graphs = optimize(MIXED, compact=True)
            self.assertEqual(parse.call_count, 1)
            self.assertEqual(choose.call_count, len(c.done))
            self.assertIs(c.program, graphs["run"].f.comp.program)
            self.assertIsNot(c.lanes, graphs["run"].f.comp.lanes)
            self.assertFalse(graphs["run"].f.comp.local_lanes)
            self.assertTrue(c.local_lanes)
        other, _ = optimize(SOURCE, compact=True)
        self.assertNotIn("run", other.info)
        self.assertFalse(other.local_lanes)

    def test_existing_store_and_neighbors(self):
        for file, layout in (
            ("queue/entity/access/bind1", "Local"),
            ("generalization/tree", "Dense"),
            ("generalization/world", "Birth"),
            ("generalization/cache", "Birth48"),
        ):
            store = (ROOT / (file + ".nova")).read_text().replace("fn run(", "fn jobs(")
            for text in (store + "\n" + SOURCE, SOURCE + "\n" + store):
                with self.subTest(layout=layout, reverse=text.startswith(SOURCE)):
                    base = compile_module(text, True, False)
                    old, graphs = optimize(text)
                    new, other = optimize(text, compact=True)
                    self.assertNotIn("compact_store", old.info["jobs"])
                    self.assertEqual(new.info, base.info)
                    self.assertEqual(new.info["jobs"]["compact_store"]["layout"], layout)
                    self.assertEqual(new.done["jobs"], base.done["jobs"])
                    self.assertEqual(new.trace["jobs"]["overflow_checks_removed"], 0)
                    self.assertEqual(new.trace["jobs"]["index_checks_removed"], 0)
                    self.assertEqual(new.trace["jobs"]["deferred"], "compact_store")
                    self.assertFalse(new.trace["jobs"]["fused"])
                    for name in old.done.keys() - {"jobs"}:
                        self.assertEqual(local_names(new.done[name]), local_names(old.done[name]))
                        self.assertEqual(new.trace[name], old.trace[name])
                        self.assertEqual(other[name].dump(), graphs[name].dump())
                    self.assertEqual(new.trace["report"]["storage_bits"], 8)
                    self.assertEqual(new.trace["report"]["index_checks_removed"], 3)

    def test_independent_controls(self):
        for pack in (False, True):
            for eliminate in (False, True):
                c, _ = optimize(MIXED, compact=True, pack=pack, eliminate=eliminate)
                self.assertEqual(c.info["run"]["compact_store"]["layout"], "Local")
                self.assertEqual(c.trace["report"]["storage_bits"], 8 if pack else None)
                self.assertEqual(c.trace["report"]["index_checks_removed"], 3 if eliminate else 0)
        limited, _ = optimize(MIXED, compact=True, budget=0)
        self.assertIn("compact_store", limited.info["run"])
        self.assertIsNone(limited.trace["report"]["storage_bits"])
        for name in ("stream", "fuse_lookup"):
            compiler, _ = optimize(MIXED, compact=True, **{name: True})
            self.assertTrue(compiler.trace["report"]["fused"])
            self.assertFalse(compiler.trace["run"]["fused"])

    def test_values_and_dispatch(self):
        source = LOOP + "\n" + SOURCE
        probe = (
            PROBE.replace("CHANNELS", "65")
            .replace("LENGTH", "194")
            .replace(
                "return 0;",
                """if (fn_first(0)!=0 || fn_first(1)!=1 || fn_first(SIZE_MAX)!=1) abort();
    return 0;""",
            )
        )
        for compact in (False, True):
            for ir in (False, True):
                c = compile_module(source, compact, ir)
                self.assertEqual("compact_store" in c.info["first"], compact)
                execute(c.build(True), probe)

    def test_two_failures(self):
        # Capacity fails on the second append before either overflowing sum.
        for cap, cause in ((1, b"stack capacity"), (2, b"overflow")):
            failures = []
            for compact in (False, True):
                for ir in (False, True):
                    c = compile_module(MIXED, compact, ir)
                    call = report_call(2, 194, weight="SIZE_MAX")
                    failures.append(trapped(f"#define NOVA_CAP {cap}\n" + c.build(True), call))
            self.assertLess(failures[0][0], 0)
            self.assertIn(cause, failures[0][1])
            self.assertEqual(len(set(failures)), 1)

    def test_cli_library(self):
        with tempfile.TemporaryDirectory() as work:
            p = Path(work) / "mixed.nova"
            p.write_text(MIXED)
            for compact in (False, True):
                for ir in (False, True):
                    flags = ["--library", p]
                    if not compact:
                        flags.append("--no-compact")
                    if ir:
                        flags.append("--opt-ir")
                    built = command(*flags, "--emit-c")
                    self.assertEqual(built.returncode, 0, built.stderr)
                    c = compile_module(MIXED, compact, ir)
                    self.assertEqual(built.stdout, c.build(True))
                    info = json.loads(command(*flags, "--inspect").stdout)
                    if ir:
                        self.assertEqual(info["report"]["ir"]["storage_bits"], 8)
                        self.assertEqual(
                            info["run"]["ir"].get("deferred"), "compact_store" if compact else None
                        )
                        for record in info.values():
                            record.pop("ir")
                    self.assertEqual(info, c.info)
            for flag in ("--no-ir-pack", "--no-ir-eliminate"):
                self.assertEqual(command(p, "--library", flag).returncode, 2)
                report = json.loads(command(p, "--library", "--opt-ir", flag, "--inspect").stdout)[
                    "report"
                ]["ir"]
                self.assertEqual(report["storage_bits"] is None, flag == "--no-ir-pack")
                self.assertEqual(report["index_checks_removed"] == 0, flag == "--no-ir-eliminate")
            self.assertEqual(command(p, "--library", "--opt-ir", "--opt-ranges").returncode, 2)

    def test_cli_main_and_errors(self):
        with tempfile.TemporaryDirectory() as work:
            p = Path(work) / "program.nova"
            for text in (
                MIXED,
                MIXED.replace("return hash", "return missing"),
                "fn main() -> usize { return 0 }",
            ):
                p.write_text(text)
                for flags in ([], ["--library"]):
                    plain = command(p, *flags, "--check")
                    ir = command(p, *flags, "--check", "--opt-ir")
                    self.assertEqual((plain.returncode, plain.stderr), (ir.returncode, ir.stderr))
            p.write_text(
                LOOP
                + """
fn main() -> i32 {
    var ids = Array<usize>()
    ids.push(first(1) % 17)
    if ids[0] == 1 { return 0 }
    return 1
}
"""
            )
            exe = Path(work) / "native"
            built = command(p, "--opt-ir", "-o", exe)
            self.assertEqual(built.returncode, 0, built.stderr)
            sp.run([exe], check=True, timeout=5)
