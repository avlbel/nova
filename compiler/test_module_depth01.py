"""Module depth must not decide validation order or partial availability."""

from unittest import TestCase

from compiler01 import Compiler, Error
import partial01

N = 2048


def chain(last):
    return "".join(f"fn f{i}(){{f{i+1}()}}\n" for i in range(N - 1)) + f"fn f{N-1}(){{{last}}}"


def records(last):
    return "".join(f"struct R{i}{{x:R{i+1}}}\n" for i in range(N - 1)) + f"struct R{N-1}{{x:{last}}}"


class ModuleDepth(TestCase):
    def diagnostic(self, source, code, pos, message):
        with self.assertRaises(Error) as caught:
            Compiler(source).check_module(True)
        error = caught.exception
        self.assertEqual((error.code, error.pos, error.message), (code, pos, message))
        return error

    def test_calls(self):
        compiler = Compiler(chain(""))
        compiler.check_module(True)
        self.assertEqual(list(compiler.done), [f"f{i}" for i in reversed(range(N))])
        self.diagnostic(chain("f702()"), "E_CYCLE", "f702", "recursive call")

    def test_partial(self):
        source = "fn first(){missing()}\n" + chain("")
        error = self.diagnostic(source, "E_UNKNOWN", "1:12", "unknown function (effects: unknown)")
        data = partial01.recover(source, error)
        self.assertIsNotNone(data)
        self.assertEqual(set(data["unknown"]), {"first"})
        self.assertEqual(len(data["checked"]), N)
        self.assertIn("f0", data["checked"])
        self.assertIsNone(partial01.recover(source + "\nfn bad(){bad()}", error))

    def test_value_types(self):
        compiler = Compiler(records("i32"))
        compiler.check_module(True)
        self.assertEqual(compiler.record_order, [f"R{i}" for i in reversed(range(N))])
        self.diagnostic(records("R101"), "E_TYPE", "R101", "recursive value type")

    def test_first_error(self):
        # Signatures precede dependencies, dependency names are sorted, bodies come last.
        self.diagnostic("fn f(x:Bad){f(x)}", "E_TYPE", "1:1", "invalid type Bad")
        self.diagnostic("fn f(){missing()\nz()\na()}\nfn z(){z()}\nfn a(){a()}",
                        "E_CYCLE", "a", "recursive call")
        # A field cannot be validated until earlier fields have finished.
        for first, last, name in (("x:B", "y:Bad", "Inner"), ("y:Bad", "x:B", "Bad")):
            source = f"struct A{{{first}\n{last}}}\nstruct B{{b:Inner}}"
            self.diagnostic(source, "E_TYPE", "B" if name == "Inner" else "A", "invalid type " + name)
