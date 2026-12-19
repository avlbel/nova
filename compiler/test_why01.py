"""An emitted check is not proof of a reachable error or an instruction count."""

import unittest
from nova01 import Compiler, Error
from impact.why.measure import rule
from impact.why.explain import explain, brief, TraceCompiler


def sample(expr, t="usize"):
    return f"fn f(a: {t}) -> usize {{ return {expr} }}"


class WhyTests(unittest.TestCase):
    def test_words_and_ranges(self):
        for task in ("band", "pair"):
            for bits in (32, 64):
                for form, n in (("typed", 1), ("wide", 2), ("field", 0)):
                    text = rule(task, form)
                    info = explain(text, "rule", bits=bits)
                    checks = info["checks"]
                    self.assertEqual(len(checks), n)
                    if form == "wide":
                        self.assertEqual(checks[0]["evidence"], "safe")
                        self.assertEqual(checks[1]["evidence"], "witness")
                        self.assertEqual(checks[1]["input"], (1 << bits) - 1)
                        self.assertNotIn("scope", info)
                        scoped = explain(text, "rule", bits=bits, hi=4095)
                        self.assertEqual(scoped["checks"], checks)
                        self.assertIn("4095", brief(scoped))
                    if form == "typed":
                        self.assertEqual(checks[0]["reason"], "range int[0..4095]")
                        self.assertEqual(checks[0]["input"], 4096)

    def test_first_failure(self):
        m = 2**64 - 1
        for expr, reason in [
            (f"({m} + a) + (1 / (a - 1))", "overflow"),
            (f"(1 / (a - 1)) + ({m} + a)", "zero divisor"),
        ]:
            result = explain(sample(expr), "f")
            seen = [r for r in result["checks"] if r.get("input") == 1]
            self.assertEqual(len(seen), 1)
            self.assertEqual(seen[0]["reason"], reason)
        report = explain(sample("(a / 0) + (1 / a)"), "f")
        self.assertEqual(
            [r["evidence"] for r in report["checks"]], ["witness", "unknown", "unknown"]
        )

    def test_independent_locations(self):
        text = sample("a + 1 + 2")
        a, b = explain(text, "f")["checks"]
        self.assertEqual(a["at"], b["at"])
        self.assertNotEqual(a["id"], b["id"])
        self.assertNotEqual(a["input"], b["input"])

    def test_unsupported(self):
        for src in [
            "fn f(a: usize) -> bool { return a > 0 && 1 / a == 0 }",
            "fn g(a: usize) -> usize { return a }\n" + sample("g(a) + 1"),
            "fn f(a: i32) -> i32 { return a + 1 }",
            "fn f(a: usize) -> usize { if a == 1 { return 0 }\nreturn a + 2 }",
        ]:
            info = explain(src, "f")
            self.assertEqual(info["model"], "unavailable")
            self.assertFalse(any(c["evidence"] == "witness" for c in info["checks"]))
            self.assertIn("неизвест", brief(info))
        for bits in (0, 16, 128):
            with self.assertRaises(ValueError):
                explain(sample("a"), "f", bits=bits)
        for hi in (-1, True, 2**64):
            with self.assertRaises(ValueError):
                explain(sample("a"), "f", hi=hi)
        with self.assertRaises(ValueError):
            explain(sample("a + 4294967296"), "f", bits=32)

    def test_identical_compilation(self):
        for s in (sample("a + 3"), sample("a + 3", "int[0..7]"), sample("1 / a")):
            plain, extra = Compiler(s), TraceCompiler(s)
            self.assertEqual(plain.build(True), extra.build(True))
            self.assertEqual(plain.info, extra.info)
        with self.assertRaises(Error) as caught:
            explain("fn f(a: usize) -> int[0..7] { return 12 }", "f")
        self.assertEqual(caught.exception.code, "E_RANGE_WRITE")

    def test_native_earliest_and_ambiguous_positions(self):
        from impact.why.replay import probe, Unsupported

        text = """struct Pair {
    n: usize
    m: usize
}
fn add(a: usize) -> usize {
    return a + 1 + 2
}
fn entry(old: Pair) -> usize {
    return add(old.n) + 1 / old.m
}
fn cycle(x: usize) -> usize {
    var i: usize = 0
    while i < x { i = i + 1 }
    return i
}
"""
        with self.assertRaises(Unsupported):
            probe(text, "entry")
        with self.assertRaises(Unsupported):
            probe(text, "cycle", run=True)
        a, b, c = probe(text, "entry", run=True, values=[(2**64 - 1, 0), (2**64 - 2, 0), (0, 0)])
        self.assertEqual(
            [(r["owner"], r["id"]) for r in (a, b, c)], [("add", 1), ("add", 2), ("entry", 1)]
        )
        self.assertEqual(a["at"], b["at"])
        self.assertEqual(c["reason"], "zero divisor")

    def test_marker_corruption(self):
        from subprocess import CompletedProcess
        from impact.why.replay import reconcile
        import signal

        def fail(msg):
            return CompletedProcess([], -signal.SIGABRT, b"", msg)

        with self.assertRaises(ValueError):
            reconcile(
                fail(b"1:2: Nova trap: overflow\n"), fail(b"1:2: Nova trap: overflow @7\n"), {}
            )
        with self.assertRaises(ValueError):
            reconcile(CompletedProcess([], 0, b"0", b""), CompletedProcess([], 0, b"1", b""), {})

    def test_replay_native_archive(self):
        from impact.why.measure import HERE, suite

        study = suite()
        self.assertEqual(len(study.replay(HERE / "native")), 132)
        for label in ("wide", "typed", "field"):
            self.assertEqual(
                (HERE / "examples" / (label + ".nova")).read_text(), rule("pair", label)
            )


class CallerTests(unittest.TestCase):
    RULE = "fn project(x: usize) -> usize { return x / 16 * 16 }\n"

    def test_sites_and_external_boundary(self):
        from impact.why.callers import analyze, compact

        source = (
            self.RULE
            + """
fn invoke(x: int[0..255]) -> usize {
    if x < 42 { return project(1 + x) }
    return project(17) + project(x / 4)
}
fn rare(x: int[0..63]) -> usize { return project(x) }
"""
        )
        open_module = analyze(source, "project")
        self.assertEqual(open_module["internal_hi"], 63)
        self.assertEqual(open_module["upper_callers"], ["invoke", "rare"])
        self.assertEqual(
            [s["bounds"] for s in open_module["sites"]], [(1, 42), (17, 17), (0, 63), (0, 63)]
        )
        # No propagation past the early return. The explicit else retains the branch fact.
        branch = source.replace(
            "return project(17) + project(x / 4)", "else { return project(17) + project(x / 4) }"
        )
        self.assertEqual(
            analyze(branch.replace("}\n    else", "} else"), "project")["sites"][2]["bounds"],
            (10, 63),
        )
        self.assertFalse(open_module["projections"])
        self.assertIn("Внешние", compact(open_module))
        closed = analyze(source, "project", closed=True)
        self.assertEqual(closed["projections"][0]["modulus"], 4)
        self.assertEqual(closed["sites"], open_module["sites"])
        with self.assertRaises(ValueError):
            analyze(source, "project", closed="true")

    def test_incomplete_or_wide(self):
        from impact.why.callers import analyze, scope

        self.assertEqual(analyze(self.RULE, "project", closed=True)["status"], "unused")
        caller = "fn use(a: usize) -> usize { return project(a % 128) }\n"
        extra = "fn other(b: usize) -> usize { return project(b) }\n"
        wide = analyze(self.RULE + caller + extra, "project", closed=True)
        self.assertEqual(wide["status"], "wide")
        self.assertFalse(wide["projections"])
        c = TraceCompiler(self.RULE + caller)
        with self.assertRaises(ValueError):
            scope(c, "project", closed=True)
        c.build(True)
        c.trace["use"].intervals.clear()
        unknown = scope(c, "project", closed=True)
        self.assertEqual(unknown["status"], "unknown")
        self.assertIsNone(unknown["internal_hi"])
        self.assertFalse(unknown["projections"])
        with self.assertRaises(ValueError):
            analyze(self.RULE.replace("x: usize", "x: int[0..7]") + extra, "project", closed=True)
        with self.assertRaises(ValueError):
            analyze(self.RULE, "missing", closed=True)

    def test_nested_or_no_narrowing(self):
        from impact.why.callers import analyze

        nested = "fn use(a: int[0..127]) -> usize { return project(project(a)) }\n"
        result = analyze(self.RULE + nested, "project", closed=True)
        self.assertEqual(len(result["sites"]), 2)
        self.assertEqual(result["status"], "wide")
        self.assertFalse(result["projections"])
        full = "fn use() -> usize { return project(18446744073709551614) }"
        result = analyze(self.RULE + full, "project", closed=True)
        self.assertEqual(result["status"], "bounded")
        self.assertFalse(result["projections"])
        correlated = "fn use(x: int[0..255]) -> usize { return project(x - x) }"
        result = analyze(self.RULE + correlated, "project", closed=True)
        self.assertEqual(result["internal_hi"], 255)  # Actual max is zero.


class PaddingTests(unittest.TestCase):
    def test_limit_and_extra_inputs(self):
        from impact.why.padding import modulus, TASKS

        for (d, hi), expected in zip(
            TASKS.values(), ((1536, 2048, 32768), (1195, 2048, 32768)), strict=True
        ):
            for mode, n in zip(("exact", "padded", "input"), expected, strict=True):
                self.assertEqual(modulus(d, hi, mode), n)
        for args in (
            (0, 1, "padded"),
            (2, 255, "input", 0, 255),
            (3, 200, "padded", 0, 255),
            (2, 180, "padded", 50, 255),
            (16, 255, "exact", 16, 255),
        ):
            with self.assertRaises(ValueError):
                modulus(*args)
        self.assertEqual(modulus(8, 0, "padded", 10, 255), 1)
        self.assertEqual(modulus(2, 180, "exact", 50, 255), 91)

    def test_small_word_exhaustive(self):
        from impact.why.padding import modulus

        maximum = 31
        for d in range(1, maximum + 1):
            for hi in range(maximum + 1):
                for shift in (0, 7, maximum):
                    for mode in ("exact", "padded", "input"):
                        try:
                            n = modulus(d, hi, mode, shift, maximum)
                        except ValueError:
                            continue
                        for x in range(maximum + 1):
                            v = (x % n) // d if mode == "input" else (x // d) % n
                            self.assertLessEqual(shift + v * d, maximum)
                            if x <= hi:
                                self.assertEqual(v, x // d)
