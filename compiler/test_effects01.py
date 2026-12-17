"""Automatic effect analysis. Exercise both successful results and diagnostics."""

import os
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from effects01 import optimize
from nova01 import Compiler, Error
from test_native01 import execute

HERE = Path(__file__).parent / "versus_c/effects"
ROW = """struct Row {
    key: usize
    extra: usize
    tag: usize
}
fn tag(n: usize) -> usize { return n % 17 }
"""


def program(extra, helpers=""):
    return (
        ROW
        + helpers
        + f"""
fn make(n: usize) -> Row {{
    return Row {{key: n, extra: {extra}, tag: tag(n)}}
}}
fn query(n: usize) -> usize {{
    let a = make(n)
    return a.key
}}
"""
    )


def trapped(code, call):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "app"
        flags = []
        if os.getenv("LANE_SANITIZE"):
            flags = [
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-no-pie",
            ]
        sp.run(
            ["cc", "-O2", *flags, "-x", "c", "-", "-o", path],
            check=True,
            text=True,
            input=code + f"int main(void) {{ {call}; return 0; }}",
        )
        result = sp.run([path], check=False, cwd=d, capture_output=True, timeout=5)
        return result.returncode, result.stderr


class Effects(unittest.TestCase):
    def test_numeric(self):
        for folder, name, maximum in [("", "checksum", 9), ("flags", "count", 64)]:
            src = (HERE / folder / "work.nova").read_text()
            for guards in (False, True):
                c, t = optimize(src, prove_arithmetic=guards)
                effect = t["effects"][name]
                self.assertEqual(effect["proof"], "intervals")
                self.assertEqual(effect["range"], (0, maximum))
                self.assertEqual('"overflow"' in c.done[name], not guards)
                site, full = t["sites"]
                self.assertNotIn("fn_" + name + "(", c.done[site["target"]])
                self.assertEqual(full["target"], "describe")
                execute(
                    c.build(library=True),
                    """
int main(void) {
    size_t a[4096], prefix=0, both=0;
    for (size_t i=0; i<4096; ++i) {
        size_t x=a[i]=i==0 ? SIZE_MAX : (i*UINT64_C(239456739871021));
        size_t p, v=0;
        if (FLAGS) {
            p=x%256;
            while (x) { x &= x-1; v++; }
        } else {
            p=x/1000000000%1000;
            for (int j=0; j<12; ++j) { v+=(x%10)*(j%2 ? 1 : 3); x/=10; }
            v=(10-v%10)%10;
        }
        prefix+=p;
        both+=p+v;
    }
    Array_0_usize xs={.len=4096,.data=a};
    if (fn_prefixes(&xs)!=prefix || fn_both(&xs)!=both) abort();
    return 0;
}
""".replace("FLAGS", str(int(bool(folder)))),
                )

    def test_traps_stay_in_order(self):
        for expr, call, msg in [
            ("n + 1", "fn_query(SIZE_MAX)", b"overflow"),
            ("1 / n", "fn_query(0)", b"zero divisor"),
            ("tag(1 / n)", "fn_query(0)", b"zero divisor"),
            ("bad(n)", "fn_query(0)", b"zero divisor"),
        ]:
            with self.subTest(expr=expr):
                src = program(expr, "fn bad(x: usize) -> usize { return 7 / x }\n")
                c, t = optimize(src, prove_arithmetic=True)
                self.assertIn("extra", t["sites"][0]["kept"])
                self.assertNotIn("bad", t["certified_arithmetic"])
                before = trapped(Compiler(src).build(library=True), call)
                self.assertLess(before[0], 0)
                self.assertIn(msg, before[1])
                self.assertEqual(before, trapped(c.build(library=True), call))

    def test_divergence(self):
        src = program(
            "relay(n)",
            """
fn forever(n: usize) -> usize { loop {} }
fn relay(n: usize) -> usize { return forever(n) }
""",
        )
        c, t = optimize(src, prove_arithmetic=True)
        for k in ("forever", "relay"):
            self.assertTrue(t["effects"][k]["may_diverge"])
            self.assertFalse(t["effects"][k]["may_trap"])
        site = t["sites"][0]
        self.assertIn("fn_relay(", c.done[site["target"]])
        self.assertEqual(site["skipped"], ["tag"])

    def test_writes(self):
        src = (
            ROW
            + """
fn mark(out: &mut Array<usize>) -> usize {
    out.push(41)
    return 5
}
fn audit(out: &mut Array<usize>) -> usize { return mark(&mut out) }
fn make(n: usize, out: &mut Array<usize>) -> Row {
    let v = audit(&mut out)
    return Row {key: n, extra: v, tag: tag(n)}
}
fn query() -> usize {
    var log = Array<usize>()
    let x = make(1, &mut log)
    return log[0] + x.key
}
"""
        )
        c, t = optimize(src, prove_arithmetic=True)
        self.assertIn("writes", t["sites"][0]["kept"]["let v"])
        self.assertEqual(t["effects"]["audit"]["writes"], ["out"])
        execute(c.build(library=True), "int main(void){return fn_query()!=42;}")

    def test_allocations(self):
        src = program(
            "allocate(n)",
            """
fn allocate(n: usize) -> usize {
    var log = Array<usize>()
    return log.len
}
""",
        )
        _, t = optimize(src)
        self.assertIn("allocation", t["sites"][0]["kept"]["extra"])

    def test_append_and_escape(self):
        src = (
            ROW
            + """
fn put(n: usize, xs: &mut Array<Row>) {
    xs.push(Row {key: n, extra: tag(n), tag: tag(n)})
}
fn sum(xs: &Array<Row>) -> usize { return xs[0].key }
fn query() -> usize {
    var rows = Array<Row>()
    put(7, &mut rows)
    return sum(&rows)
}
fn expose() -> Row {
    var rows = Array<Row>()
    put(7, &mut rows)
    return rows[0]
}
"""
        )
        c, t = optimize(src)
        a, b = t["sites"]
        self.assertEqual(a["skipped"], ["extra", "tag"])
        self.assertEqual(b["target"], "put")
        execute(
            c.build(library=True),
            "int main(void){return fn_query()!=7 || fn_expose().f_extra!=7;}",
        )

    def test_budget_and_dependency(self):
        src = program("tag(n)").replace(
            "return Row {key: n, extra: tag(n)",
            """let x = tag(n)
    return Row {key: x, extra: x""",
        )
        c, t = optimize(src)
        self.assertIn("fn_tag(", c.done[t["sites"][0]["target"]])
        self.assertEqual(optimize(src, budget=0)[1]["sites"][0]["target"], "make")
        with self.assertRaises(Error):
            optimize(program("missing(n)"))

    def test_proof_limits(self):
        for cond, step in [
            ("i < 9999", "i + 1"),
            ("i < n", "i + 1"),
            ("i < 2", "i"),
            ("i < 2", "n + 1"),
            ("2147483647 + 1 < 4", "i + 1"),
        ]:
            with self.subTest(cond=cond, step=step):
                src = program(
                    "maybe(n)",
                    f"""
fn maybe(n: usize) -> usize {{
    var i: usize = 0
    while {cond} {{ i = {step} }}
    return i
}}
""",
                )
                _, t = optimize(src, prove_arithmetic=True)
                self.assertNotIn("maybe", t["certified_arithmetic"])
                self.assertIn("extra", t["sites"][0]["kept"])
