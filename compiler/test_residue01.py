"""Two exact local transformations, including refusal and the first diagnostic."""

from collections import Counter
import os
import signal
import subprocess as sp
import tempfile
import unittest

from nova01 import Compiler
from trials.repair.native import SAN
from versus_c.residue.kernels import LIMIT, primary
from versus_c.residue.lower import Experiment, cut
from versus_c.residue.measure import experiment


class Residue(unittest.TestCase):
    def test_partition(self):
        for d in range(34):
            for lo in range(64):
                for hi in range(lo, 64):
                    plan = cut((lo, hi), d)
                    expected = bool(d and d & (d - 1) and hi // d == lo // d + 1)
                    self.assertEqual(bool(plan), expected)
                    if plan:
                        for x in range(lo, hi + 1):
                            offset = plan.high if x >= plan.high else plan.low
                            self.assertEqual(x - offset, x % d)
        self.assertIsNone(cut((0, 2**32), 2**32 - 1))
        self.assertIsNone(cut((-1, 1), 3))
        self.assertIsNone(cut((9, 2), 7))

    def test_factorial(self):
        choices = primary()
        ref = Compiler(choices["base"].text)
        code = ref.build(True)
        for select in (False, True):
            for affine in (None, "combine"):
                c = Experiment(choices["base"].text, select=select, affine=affine)
                new = c.build(True)
                self.assertEqual(bool(c.cuts), select)
                self.assertEqual(c.pairs, ["2:16"] if affine else [])
                self.assertEqual(c.info, ref.info)
                if not select and not affine:
                    self.assertEqual(new, code)
                else:
                    self.assertNotEqual(new, code)

    def test_negative(self):
        for expr in (
            "x % 79",
            "(x % 27 + 2) % 8",
            "(x % 57) % 7",
            "(x % 17) % 23",
            "(x % 9) % 0",
            "(x % 30) % x",
            "(x * 3) + 2",
            "x * 3 + x",
            "x * 0 + 1",
            "x * 7 + 0",
        ):
            text = "fn run(x: usize) -> usize { return " + expr + " }"
            compiler = Experiment(text, select=True, affine="combine")
            self.assertEqual(compiler.build(True), Compiler(text).build(True), expr)
        text = "fn run(x: i32) -> i32 { return ((x*3+2)%43+76)%84 }"
        self.assertEqual(
            Experiment(text, select=True, affine="combine").build(True), Compiler(text).build(True)
        )

    def execute(self, src, main, args, style=True):
        flags = SAN if os.getenv("RESIDUE_SANITIZE") else []
        with tempfile.TemporaryDirectory() as tmp:
            comp = Experiment(src, select=style, affine="combine")
            ref = None
            for c in (Compiler(src), comp):
                code = c.build(True)
                sp.run(
                    ["cc", "-O2", "-std=c11", *flags, "-x", "c", "-", "-o", "app"],
                    input=code + main,
                    text=True,
                    check=True,
                    cwd=tmp,
                )
                results = []
                for x in args:
                    p = sp.run(["./app", str(x)], cwd=tmp, capture_output=True, timeout=10)
                    results.append((p.returncode, p.stdout, p.stderr))
                if c is comp:
                    self.assertEqual(results, ref)
                else:
                    ref = results
            return comp, results

    def test_once(self):
        src = """struct State { n: usize }
fn next(s: &mut State) -> usize {
    s.n = s.n + 1
    return s.n
}
fn run(x: usize) -> usize {
    var s = State { n: x }
    let y = ((next(&mut s) * 5 + 2) % 23 + 65) % 37
    return y + s.n
}"""
        main = """
int main(void) {
    for (size_t i=0;i<65536;i++) {
        size_t y=((i+1)*5+2)%23;
        if(fn_run(i)!=(y+65)%37+i+1) return 1;
    }
    return 0;
}
"""
        c, results = self.execute(src, main, [0])
        self.assertEqual(results, [(0, b"", b"")])
        self.assertEqual((len(c.cuts), len(c.pairs)), (1, 1))

    def test_first_failure(self):
        src = """fn run(x: usize) -> usize {
    return ((x * 3 + 2) % 43 + 76) % 84 + 1 / (x % 2)
}"""
        main = """
int main(int argc, char **argv){
    printf("%zu", fn_run(strtoull(argv[1],NULL,10)));
    return 0;
}
"""
        c, results = self.execute(src, main, [1, 0, LIMIT // 3, LIMIT // 3 + 1, LIMIT])
        self.assertEqual((len(c.cuts), len(c.pairs)), (1, 1))
        self.assertEqual(results[0][0], 0)
        self.assertIn(b"zero divisor", results[1][2])
        for r in results[2:]:
            self.assertEqual(r, (-signal.SIGABRT, b"", b"2:14: Nova trap: overflow\n"))

    def test_schedule(self):
        study = experiment()
        rows = list(study.schedule())
        keys = Counter((r["tool"], r["order"], r["a"], r["b"], r["flip"]) for r in rows)
        self.assertEqual(set(keys.values()), {20})
        self.assertEqual(len(keys), 2 * 2 * 2 * len(study.cases["B"].pairs))
        self.assertEqual(rows, list(study.schedule()))

    def test_transfer(self):
        from versus_c.residue import transfer

        study = transfer.experiment()
        self.assertEqual(len(study.cases), 6)
        for name, case in study.cases.items():
            f = transfer.FORMULAS[name]
            xs, ys, _ = case.samples["random"]
            self.assertEqual(Counter(xs), Counter({i: 8 for i in range(4096)}))
            self.assertEqual(ys, list(map(f.compute, xs)))
            self.assertEqual(case.samples["short"][:2], (xs[:31], ys[:31]))
            for k in case.kernels.values():
                k.generate()
            if f.scale != 1:
                last = (LIMIT - f.bias) // f.scale
                f.compute(last)
                with self.assertRaises(OverflowError):
                    f.compute(last + 1)

    def test_verdict(self):
        from versus_c.residue.verdict import benefit
        from versus_c.residue.comparison import verdict
        from versus_c.residue.transfer import FORMULAS

        def rows(n):
            return [(100, n, flip, 1, 1) for flip in [0, 1] * 16]

        self.assertTrue(benefit(rows(95)))
        self.assertFalse(benefit(rows(96)))
        self.assertFalse(benefit(rows(80)[:16] + rows(101)[16:]))
        self.assertFalse(benefit([r if not r[2] else (100, 101, 1, 1, 1) for r in rows(80)]))
        groups = {
            (name, "gcc", order, "base", "offset"): rows(92)
            for name in FORMULAS
            for order in ("short", "random", "grouped")
        }

        def result():
            return verdict(groups, "gcc", "offset")

        groups["wide", "gcc", "random", "base", "offset"] = rows(151)
        groups["A", "gcc", "short", "base", "offset"] = rows(106)
        self.assertTrue(result()["passed"])
        self.assertEqual(result()["short"], ["A"])
        groups["B", "gcc", "random", "base", "offset"] = rows(106)
        self.assertFalse(result()["passed"])
        self.assertEqual(result()["losses"], ["B"])

    def test_cycles_and_normalization(self):
        from versus_c.residue.cycle import sequences
        from versus_c.residue.sensitivity import contrast

        xs = list(range(64)) * 2
        data = sequences(xs)
        for key, n in (("repeat", 1), ("varied", 8)):
            seq = data[key]
            self.assertEqual(len(seq), len(xs) * 8)
            blocks = [tuple(seq[start : start + len(xs)]) for start in range(0, len(seq), len(xs))]
            self.assertEqual(len(set(blocks)), n)
            for block in blocks:
                self.assertEqual(sorted(block), sorted(xs))
        repeat = [(20, 10)] * 8
        self.assertEqual(contrast(repeat, [(40, 20)] * 8), (1, 1, 1))
        self.assertEqual(contrast(repeat, [(40, 30)] * 4 + [(40, 40)] * 4), (1.75, 1.5, 2))

    def test_shift_boundaries(self):
        for d in (3, 5, 7, 9, 37, 43, 60, 84, 127, 257, 2**31 + 1, 2**32 - 1):
            k = (d - 1).bit_length()
            for v in (0, d - 1, d, d + 1, 2 * d - 1):
                q = (v + (1 << k) - d) >> k
                self.assertEqual(v - q * d, v % d)
        # Compare actual C code near the largest usable cut with nonzero L as well.
        src = """fn run(n: usize) -> usize {
    if n <= 4294967295 { return n % 4294967295 }
    return (n % 91 + 164) % 97
}"""
        main = """
int main(void){
    const size_t xs[]={0,4294967293,4294967294,4294967295,
                       UINT64_C(4294967296),SIZE_MAX-1,SIZE_MAX};
    for(size_t i=0;i<sizeof(xs)/sizeof(xs[0]);i++){
        size_t x=xs[i];
        if(fn_run(x)!=(x<=4294967295 ? x%4294967295 : (x%91+164)%97))return 1;
    }
    return 0;
}
"""
        c, results = self.execute(src, main, [0], style="shift")
        self.assertEqual(len(c.cuts), 2)
        self.assertEqual(results, [(0, b"", b"")])

    def test_existing_targets(self):
        from versus_c.residue.ean import SOURCE, experiment as ean
        from versus_c.residue.corpus import audit

        row = audit("versus_c/effects/work.nova")
        self.assertEqual((row["accepted"], row["choose_sites"], row["choose_changed"]), (1, 1, 1))
        case = ean().cases["ean"]
        src = (SOURCE / "work.nova").read_text()
        self.assertTrue(case.kernels["base"].text.startswith(src))
        self.assertEqual(case.samples["random"][1][3], 4001)
        self.assertEqual(case.samples["random"][0][:4], [0, 1, 999999999999, 400638133393])
        self.assertEqual(Counter(case.samples["random"][0]), Counter(case.samples["grouped"][0]))
        for name in ("choose", "offset", "shift"):
            self.assertNotEqual(case.kernels["base"].generate(), case.kernels[name].generate())

    def test_explanation(self):
        from versus_c.residue.explain import explain

        program = primary()["base"].text
        record = explain(program, "rule")
        self.assertTrue(record["may_trap"])
        self.assertTrue(record["generated_c_changed"])
        merge, wide, local = record["operations"]
        self.assertEqual(merge["max_input"], "(SIZE_MAX-2)/3")
        self.assertTrue(merge["emitted"])
        self.assertFalse(wide["emitted"])
        self.assertTrue(local["emitted"])
        self.assertEqual(local["left_on_success"], (76, 118))
        self.assertEqual(local["multiples"], [0, 84])
        with self.assertRaises(ValueError):
            explain(program, "absent")
        for code, reason in (
            ("x%0", "nonpositive"),
            ("x%8", "power_of_two"),
            ("x%x", "not_literal"),
            ("(x*3)+2", "different_sites"),
            ("(x%50)%5", "multiple_boundaries"),
            ("(x%7)%13", "single_quotient"),
        ):
            report = explain("fn f(x: usize) -> usize { return " + code + " }", "f")
            self.assertEqual(report["operations"][-1]["reason"], reason)
            self.assertFalse(report["generated_c_changed"])

    def test_pricing_schedule(self):
        from versus_c.residue.price import schedule

        counts = Counter((r["case"], r["a"], r["b"], r["flip"]) for r in schedule())
        self.assertEqual(len(counts), 20)
        self.assertEqual(set(counts.values()), {12})

    def test_fixed_policy(self):
        from types import SimpleNamespace
        from versus_c.residue.holdout import POLICY, policy

        study = SimpleNamespace(cases={"fresh": None})
        groups = {}
        for tool, mode in POLICY.items():
            for a, x in (("base", 120), ("c", 100)):
                groups["fresh", tool, "words", a, mode] = [
                    (x, 110, i % 2, 1000, 32768) for i in range(24)
                ]
        self.assertTrue(all(r[-1] for r in policy(study, groups)))
        groups["fresh", "gcc", "words", "base", "shift_joint"][0] = (120, 110, 0, 1000, 32769)
        self.assertFalse(all(r[-1] for r in policy(study, groups)))
