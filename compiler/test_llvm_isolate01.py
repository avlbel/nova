"""An isolated profile must not rewrite unselected library functions."""

import unittest

from llvm_backend01 import backend, scalar
from versus_c.llvm01 import isolate, loop_hint, stage_cases

SOURCES = stage_cases.sources()
ADJ = SOURCES["adjacent"]
PEER = "fn peer" + SOURCES["refusal"].split("fn work", 1)[1]
CALL = """
fn relay(a: &mut Array<Item>) -> usize {
    return work(a)
}
"""


class Isolate(unittest.TestCase):
    def assert_stock(self, text, version, mode):
        ir, chosen = isolate.lower(text, version, mode)
        self.assertEqual(chosen, ())
        self.assertEqual(ir, backend.lower(text, library=True)[0])

    def test_refusals(self):
        for name, text in SOURCES.items():
            for mode in isolate.CANDIDATES:
                with self.subTest(name=name, mode=mode):
                    self.assert_stock(text, 17, mode)
                    if name != "adjacent":
                        self.assert_stock(text, 19, mode)
        for text in (
            "fn f(v: usize) -> usize { return v }",
            ADJ.replace("return write", "return read"),
            ADJ.replace("id: i32", "id: bool"),
            ADJ + CALL,
        ):
            for mode in isolate.CANDIDATES:
                self.assert_stock(text, 19, mode)

    def test_solo_matches_previous_proof(self):
        expected = loop_hint.Profile().lower(ADJ, "loop64")
        for mode in isolate.CANDIDATES:
            self.assertEqual(isolate.lower(ADJ, 19, mode), (expected, ("work",)))

    def test_per_function(self):
        text = ADJ + PEER
        ir, chosen = isolate.lower(text, 19, "local")
        self.assertEqual(chosen, ("work",))
        self.assertEqual(ir.count(loop_hint.HINT), 1)
        self.assert_stock(text, 19, "solo")
        self.assert_stock(text, 17, "local")
        # A caller cannot silently inherit a new body through inlining.
        other = "fn pick" + ADJ.split("fn work", 1)[1]
        ir, chosen = isolate.lower(text + CALL + other, 19, "local")
        self.assertEqual(chosen, ("pick",))
        ir, chosen = isolate.lower(text + other, 19, "local")
        self.assertEqual(chosen, ("work", "pick"))
        self.assertIn("!llvm.loop !1", ir)

    def test_validation(self):
        with self.assertRaises(scalar.Unsupported) as caught:
            isolate.lower(ADJ + "fn g() { var a = Array<i32>() }", 19, "local")
        self.assertEqual(caught.exception.function, "g")
