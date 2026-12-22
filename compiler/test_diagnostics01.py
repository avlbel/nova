"""Source errors for agents. Text diagnostics remain the compatibility surface."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from nova01 import Compiler, Error

HEADER = """struct Row { id: i32 }
fn shift(a: &mut Array<Row>) -> i32 {
"""
LOCAL = "struct Row { id: i32 }\nfn shift() -> i32 { var a = Array<Row>()\n"
BORROW = "    let r = &a[0]\n"
REMOVE = "    a.remove(0)\n"
USE = "    return r.id\n"
EXAMPLE = HEADER + BORROW + REMOVE + USE + "}\n"
CLI = Path(__file__).with_name("nova01.py")


def site(role, pos, name="r"):
    return dict(name=name, role=role, pos=pos)


class BorrowDiagnostics(unittest.TestCase):
    def sites(self, source, pos, *expected):
        with self.assertRaises(Error) as caught:
            Compiler(source).build(True)
        error = caught.exception
        self.assertEqual((error.code, error.pos), ("E_BORROW", pos))
        self.assertEqual(list(error.related), list(expected))

    def test_three_sites(self):
        for text in (EXAMPLE, EXAMPLE.replace("\n", "\r\n")):
            self.sites(text, "4:5", site("borrow", "3:13"), site("use", "5:12"))
        body = BORROW + "    let x = r.id\n" + REMOVE + "    return x\n}"
        Compiler(LOCAL + body).build(True)
        # With a live exclusive parameter the earlier read is already rejected.
        self.sites(HEADER + body, "4:13")

    def test_only_enclosing_continuation(self):
        text = (
            HEADER
            + BORROW
            + "    if true {\n"
            + REMOVE
            + """    } else {
        return r.id
    }
"""
            + USE
            + "}"
        )
        self.sites(text, "5:5", site("borrow", "3:13"), site("use", "9:12"))

    def test_repeated_name_and_unicode(self):
        text = (
            LOCAL
            + """    if false {
        let r = &a[0]
        return r.id
    }
    let s = "ёж"
"""
            + BORROW
            + REMOVE
            + USE
            + "}"
        )
        self.sites(text, "9:5", site("borrow", "8:13"), site("use", "10:12"))
        text = (
            HEADER
            + """    if true {
"""
            + BORROW
            + REMOVE
            + """    }
    let r = &a[0]
"""
            + USE
            + "}"
        )
        # A conservative name match outside the block is not a use of this binding.
        self.sites(text, "5:5", site("borrow", "4:13"))

    def test_loop_use(self):
        text = (
            LOCAL
            + BORROW
            + """    while r.id > 0 {
"""
            + REMOVE
            + """    }
    return 0
}"""
        )
        self.sites(text, "5:5", site("borrow", "3:13"), site("loop_use", "4:11"))

    def test_binding_from_call_and_copy(self):
        prefix = "fn identity(x: &Row) -> &Row { return x }\n"
        text = prefix + HEADER + "    let r = identity(&a[0])\n" + REMOVE + USE + "}"
        self.sites(text, "5:5", site("binding", "4:13"), site("use", "6:12"))
        text = HEADER + BORROW + "    let t = r\n" + REMOVE + "    return t.id\n}"
        self.sites(text, "5:5", site("binding", "4:13", "t"), site("use", "6:12", "t"))

    def test_same_statement_and_anonymous_argument(self):
        text = LOCAL + BORROW + "    a[0].id = r.id\n    return 0\n}"
        self.sites(text, "4:5", site("borrow", "3:13"), site("statement_use", "4:15"))
        text = (
            "fn pair(x: &Row, y: &mut Row) {}\n"
            + HEADER
            + "    pair(&a[0], &mut a[0])\n    return 0\n}"
        )
        self.sites(text, "4:17")

    def test_later_shadowing_does_not_invent_a_use(self):
        # The suffix has not been type-checked. A later invalid binding must not
        # cause an occurrence of the new name to be cited for the original one.
        text = (
            HEADER
            + BORROW
            + REMOVE
            + """    if true {
        let r = &a[0]
        return r.id
    }
    return 0
}"""
        )
        self.sites(text, "4:5", site("borrow", "3:13"))

    def test_columns_are_not_utf8_byte_offsets(self):
        text = (
            HEADER
            + BORROW
            + REMOVE
            + """    let s = "ёж" == "p" && r.id > 0
    return 0
}"""
        )
        self.sites(text, "4:5", site("borrow", "3:13"), site("use", "5:28"))

    def test_scope_matrix(self):
        from itertools import product
        from ir01 import optimize
        from llvm_backend01.backend import lower

        checks = (
            lambda s: Compiler(s).build(True),
            lambda s: optimize(s, library=True),
            lambda s: lower(s, library=True),
        )
        cases = (
            ("", ""),
            ("if true {\n", "} else { return NAME.id }\n"),
            ("if false { return NAME.id } else {\n", "}\n"),
            ("while false {\n", "}\n"),
        )
        for (start, end), ref, name, op, eol in product(
            cases,
            ("&", "&mut "),
            ("x", "row_27"),
            ("remove", "truncate"),
            ("\n", "\r\n"),
        ):
            binding = f"    let {name} = {ref}a[0]\n"
            head = (HEADER + binding + start).replace("NAME", name)
            tail = end.replace("NAME", name) + f"    return {name}.id\n}}"
            source = (head + f"    a.{op}(0)\n" + tail).replace("\n", eol)
            primary = str(1 + head.count("\n")) + ":5"
            use = str(source.count("\n")) + ":12"
            with self.subTest(source=source):
                for check in checks:
                    with self.assertRaises(Error) as caught:
                        check(source)
                    error = caught.exception
                    self.assertEqual((error.code, error.pos), ("E_BORROW", primary))
                    self.assertEqual(
                        error.related,
                        (
                            site("borrow", f"3:{12 + len(name)}", name),
                            site("use", use, name),
                        ),
                    )

    def test_function_name_is_not_a_reference_read(self):
        text = (
            "fn r() -> i32 { return 1 }\n"
            + HEADER
            + BORROW
            + REMOVE
            + "    return r()\n}"
        )
        self.sites(text, "5:5", site("borrow", "4:13"))


class DiagnosticCLI(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.src = Path(d.name) / "пример.nova"
        self.out = self.src.with_suffix(".json")
        self.out.write_bytes(b"previous")

    def invoke(self, text, *opts, status=1):
        self.src.write_text(text, encoding="utf-8")
        p = subprocess.run(
            [sys.executable, "-S", CLI, "--library", self.src, *opts],
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(p.returncode, status, p.stderr)
        self.assertEqual(self.out.read_bytes(), b"previous")
        return p

    def test_all_frontends(self):
        message = "overlapping access through r"
        for flags in ([], ["--opt-ir"], ["--backend", "llvm"]):
            with self.subTest(flags=flags):
                p = self.invoke(EXAMPLE, *flags, "--check")
                self.assertEqual(p.stdout, b"")
                self.assertEqual(
                    p.stderr, f"{self.src}: 4:5: E_BORROW: {message}\n".encode()
                )
                p = self.invoke(
                    EXAMPLE, *flags, "--diagnostics=json", "--inspect", "-o", self.out
                )
                self.assertEqual(p.stdout, b"")
                self.assertEqual(len(p.stderr.splitlines()), 1)
                self.assertEqual(
                    json.loads(p.stderr),
                    dict(
                        source=str(self.src),
                        pos="4:5",
                        code="E_BORROW",
                        message=message,
                        related=[site("borrow", "3:13"), site("use", "5:12")],
                    ),
                )

    def test_success_and_other_errors(self):
        source = "fn f(n: usize) -> usize { return n }"
        args = ["--inspect", "--diagnostics=json"]
        for flags in ([], ["--opt-ir"], ["--backend", "llvm"]):
            good = self.invoke(source, *flags, *args, status=0)
            self.assertEqual(good.stderr, b"")
            self.assertEqual(
                good.stdout, self.invoke(source, *flags, "--inspect", status=0).stdout
            )
            for s, code in (
                ("fn @bad() {}", "E_SYNTAX"),
                ("fn f() { missing() }", "E_UNKNOWN"),
            ):
                p = self.invoke(s, *flags, *args)
                self.assertEqual(p.stdout, b"")
                error = json.loads(p.stderr)
                self.assertEqual((error["code"], error["related"]), (code, []))
        p = self.invoke("fn f(x: String) {}", "--backend", "llvm", *args)
        self.assertEqual(json.loads(p.stderr)["code"], "E_LLVM_SCOPE")
