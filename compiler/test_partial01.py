"""Incomplete programs must never look pure because a callee is missing."""

import hashlib
import unittest

from compiler01 import Compiler, Error
from impact.samples import examples
import partial01

SAMPLE = examples()["unknown"][1]


class Partial(unittest.TestCase):
    def read(self, text):
        with self.assertRaises(Error) as caught:
            Compiler(text).build(True)
        return partial01.recover(text, caught.exception)

    def test_chain(self):
        data = self.read(SAMPLE)
        self.assertEqual(data["status"], "unknown")
        self.assertEqual(data["sha256"], hashlib.sha256(SAMPLE.encode()).hexdigest())
        self.assertEqual(set(data["checked"]), {"stable"})
        self.assertFalse(data["checked"]["stable"]["may_trap"])
        bad = data["unknown"]
        self.assertEqual(set(bad), {"leaf", "relay", "top"})
        for caller, callee, site in (
            ("leaf", "external", "3:12"),
            ("relay", "leaf", "5:38"),
            ("top", "relay", "6:36"),
        ):
            self.assertEqual(
                bad[caller],
                dict(
                    unknown_effects=True,
                    callee=callee,
                    site=site,
                    reason="missing" if caller == "leaf" else "dependency",
                ),
            )

    def test_unrelated_functions_after_error(self):
        extra = """
fn use(a:&mut Array<i32>) { a.push(3) }
fn identity(n:usize)->usize { return n }
fn sub(n:usize)->usize { return identity(n) }
fn bad()->usize { return identity(external(0)) }
"""
        data = self.read(SAMPLE + extra)
        self.assertEqual(data["unknown"]["bad"]["callee"], "external")
        self.assertTrue(data["checked"]["use"]["writes"])
        full = Compiler(SAMPLE + extra + "fn external(n:usize)->usize { return n }")
        full.build(True)
        for key, row in data["checked"].items():
            self.assertEqual(row, full.info[key])

    def test_short_circuit_and_method(self):
        data = self.read("""
fn test() -> bool { return false && missing() }
fn other(a: &Array<i32>) -> usize { return a.len }
fn ok(a:&mut Array<i32>) { let test=1
 a.push(test) }
fn f(a:&mut Array<i32>) { a.push(unknown()) }
""")
        self.assertEqual(set(data["checked"]), {"other", "ok"})
        self.assertEqual(set(data["unknown"]), {"test", "f"})

    def test_multiple_sinks_and_cycle(self):
        data = self.read("""
fn main0() -> i32 { return gone() }
fn recurse() -> i32 { return recurse() + main0() }
fn use() -> i32 { return recurse() + other() }
""")
        self.assertEqual(data["checked"], {})
        self.assertEqual(data["unknown"]["use"]["callee"], "other")
        self.assertEqual(data["unknown"]["recurse"]["callee"], "main0")

    def test_reject_incomplete_evidence(self):
        for text in (
            "fn bad()->usize{return x()()}",
            "fn broken() -> i32 { return true }",
            SAMPLE + "struct Bad { a: Nonexistent }",
            SAMPLE + "fn later()->usize{return true}",
            SAMPLE + "fn c() { c() }",
            SAMPLE + "fn syntax( ",
        ):
            with self.subTest(text=text):
                self.assertIsNone(self.read(text))

    def test_different_error(self):
        self.assertIsNone(partial01.recover(SAMPLE, Error("3:12", "wrong")))
        self.assertIsNone(
            partial01.recover(SAMPLE, Error("5:38", "wrong", "E_UNKNOWN"))
        )
