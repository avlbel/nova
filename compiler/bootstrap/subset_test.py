"""Negative cases must be valid ordinary Nova, or fail with the original error."""

from unittest import TestCase
from subset import HERE, Compiler, Error, Outside, check


class Boundary(TestCase):
    def test_example(self):
        src = (HERE / "probe.nova").read_text()
        self.assertEqual(check(src), Compiler(src).build(True))

    def test_outside(self):
        for source, why in (
            ("entity Row { key: usize }", "entity"),
            ("struct X { k: usize }\nstruct Pair { x: X }", "non-scalar field"),
            ("fn f(a: Array<usize>) -> usize { return a.len }", "signature"),
            ("fn f() { var x = Pool<i32>() }", "owner"),
            ("fn f() { var x: int[0..3] = 1 }", "binding"),
            ("fn f(a: &mut Array<i32>) { a.truncate(0) }", "method"),
        ):
            with self.subTest(source=source):
                Compiler(source).build(True)
                with self.assertRaisesRegex(Outside, why):
                    check(source)

    def test_first_error(self):
        for source in (
            "fn f() -> i32 { return f() }",
            "fn f() { return missing }",
            "fn f( {",
        ):
            with self.assertRaises(Error) as actual:
                check(source)
            with self.assertRaises(Error) as expected:
                Compiler(source).build(True)
            self.assertEqual(str(expected.exception), str(actual.exception))
