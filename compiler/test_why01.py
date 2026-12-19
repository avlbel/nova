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
