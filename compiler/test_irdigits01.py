"""Preserve checked C when the signed split-sum guard cannot be proved."""

import json
from pathlib import Path
from unittest import TestCase

from ir01 import optimize
from test_native01 import execute
from test_integration01 import BIND, command

HERE = Path(__file__).parent / "versus_c/llvm01"
ONE = HERE / "close.nova"
TWO = HERE / "direct.nova"
ARGS = ("--library", "--opt-ir", "--ir-digits")


class SignedDigits(TestCase):
    def test_public_guard(self):
        for path, bases in ((ONE, [2097152]), (TWO, [1048576, 1048576])):
            with self.subTest(path=path):
                result = command(*ARGS, "--inspect", path)
                self.assertEqual(result.returncode, 0, result.stderr)
                after = json.loads(result.stdout)
                facts = after["work"]["ir"].pop("digits")
                self.assertTrue(facts["applied"])
                self.assertEqual(facts["radices"], bases)
                self.assertEqual(facts["pair_limit_exclusive"], min(bases))
                self.assertEqual(facts["window_pairs"], 1024)
                self.assertEqual(facts["fallback"], "checked")
                self.assertEqual(facts["source"], "items")
                self.assertIn("loop", facts)
                old = command("--library", "--opt-ir", "--inspect", path)
                self.assertEqual(after, json.loads(old.stdout))
                built = command(*ARGS, "--emit-c", "--no-ir-pack", "--no-compact", path)
                self.assertEqual(built.returncode, 0, built.stderr)
                self.assertIn(f"if (nv_pairs < {min(bases)})", built.stdout)
                self.assertIn("overflow", built.stdout.split("} else {")[-1])

    def test_other_names_and_radices(self):
        text = TWO.read_text().replace("stock", "level").replace("work", "fold")
        text = text.replace("1048576", "16", 4).replace("1048576", "4")
        comp, _ = optimize(text, digits=True)
        self.assertIn("if (nv_pairs < 4)", comp.build(True))
        info = comp.trace["fold"]["digits"]
        self.assertEqual(info["radices"], [16, 4])
        self.assertEqual(info["fields"], ["id", "level"])

    def test_noncanonical_digits(self):
        # Both paths must agree on individual fields even though 6 = 1*8 - 2.
        text = ONE.read_text().replace("2097152", "8")
        out = optimize(text, digits=True)[0]
        execute(
            out.build(True),
            """
#include <assert.h>
int main(void) {
    S_Item rows[9] = {{0,7},{1,2},{2,-3},{3,0},{3,0},{3,0},{3,0},{3,0},{3,0}};
    NStack st = {rows,9,1,9};
    Array_0_Item a = {{&st,0,1},0,rows};
    assert(fn_work(&a).f_count == 0);
    for (size_t n=4; n<=9; ++n) {
        a.len=n;
        S_Stats s=fn_work(&a);
        assert(s.f_count==3 && s.f_time_high==1 && s.f_time_low==-2);
    }
}
""",
        )

    def test_unresolved_sign(self):
        out = optimize(ONE.read_text(), digits=True)[0]
        execute(
            out.build(True),
            """
#include <assert.h>
int main(void) {
    S_Item rows[1026] = {{1,-7}};
    NStack st = {rows,1026,1,1026};
    Array_0_Item a = {{&st,0,1},1026,rows};
    S_Stats s=fn_work(&a);
    assert(s.f_count==1 && s.f_time_high==0 && s.f_time_low==-7);
}
""",
        )

    def test_refusals(self):
        text = TWO.read_text()
        for old, new in (
            ("&Array", "&mut Array"),
            ("i + 1 <", "i + 2 <"),
            ("th + tl", "th + vl"),
            ("th + row", "tl + row"),
            ("tl = tl %", "tl = vl %"),
            ("count + 1", "count + 2"),
            ("time_low: tl", "time_low: th"),
            ("1048576", "3"),
        ):
            with self.subTest(new=new):
                other = text.replace(old, new)
                self.assertNotEqual(other, text)
                out = optimize(other, digits=True)[0]
                self.assertEqual(out.build(True), optimize(other)[0].build(True))
                facts = out.trace["work"]["digits"]
                self.assertFalse(facts["applied"])
                self.assertTrue(facts["reason"])

    def test_mixed_and_compact(self):
        src = ONE.read_text() + "\nfn plain(k: i32) -> i32 { return k }"
        comp = optimize(src, digits=True)[0]
        self.assertTrue(comp.trace["work"]["digits"]["applied"])
        self.assertFalse(comp.trace["plain"]["digits"]["applied"])
        opt = optimize(BIND, digits=True, compact=True)[0]
        self.assertEqual(opt.build(True), optimize(BIND, compact=True)[0].build(True))
        self.assertFalse(
            any(f.get("digits", {}).get("applied") for f in opt.trace.values())
        )

    def test_conflicts(self):
        for key in (
            "eliminate",
            "stream",
            "project",
            "select",
            "split_frame",
            "prove_count",
            "prove_sum",
            "reserve",
            "fuse_lookup",
        ):
            option = "view" if key == "reserve" else key != "eliminate"
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "digit"):
                optimize(ONE.read_text(), digits=True, **{key: option})
        for rest in (
            (),
            ("--opt-ir", "--ir-count"),
            ("--opt-ir", "--ir-sum"),
            ("--opt-ir", "--no-ir-eliminate"),
            ("--opt-ir", "--ir-reserve", "plain"),
            ("--opt-ir", "--ir-fusion", "select"),
            ("--backend", "llvm"),
        ):
            with self.subTest(rest=rest):
                p = command("--library", "--inspect", "--ir-digits", *rest, ONE)
                self.assertEqual(p.returncode, 2)
                self.assertIn("--ir-digits", p.stderr)
                self.assertNotIn("Traceback", p.stderr)
