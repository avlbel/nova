"""Broad, shallow guard conditions must not consume one frame per term."""

import unittest

from compiler01 import Compiler
from ir01 import optimize
from partial01 import recover
from syntax01 import Error


def source(width, kind="if", tail="", extra=""):
    terms = " && ".join(f"let v{i}=jobs[h]" for i in range(width))
    return f"""entity Job {{key:usize\ncost:i32}}
fn use(jobs:&Store<Job>,h:Job?)->i32{{
 {kind} {terms}{tail}{{return v{width-1}.cost}}
 return 0
}}
{extra}"""


class Wide(unittest.TestCase):
    def test_bindings(self):
        for kind in ("if", "while"):
            with self.subTest(kind=kind):
                text = source(1024, kind)
                plain = Compiler(text)
                code = plain.build(True)
                self.assertIn("fn_use(", code)
                optimized, graphs = optimize(text, library=True)
                self.assertIn("fn_use(", optimized.build(True))
                self.assertEqual(list(graphs), ["use"])

    def test_local_owner_and_invalidation(self):
        text = source(512, tail=" && i<a.len && shrink(&mut a) && a[i]>0",
                      extra="fn shrink(a:&mut Array<usize>)->bool{a.truncate(0)\nreturn true}")
        text = text.replace(" if let", " var a=Array<usize>()\na.push(1)\nlet i:usize=0\nif let")
        for normalize in (False, True):
            c, _ = optimize(text, library=True, normalize=normalize)
            c.build(True)
            self.assertIn("index_of(", c.done["use"])

    def test_partial(self):
        text = source(512, extra="fn bad()->i32{return missing()}")
        with self.assertRaises(Error) as caught:
            Compiler(text).build(True)
        self.assertEqual(caught.exception.code, "E_UNKNOWN")
        report = recover(text, caught.exception)
        self.assertEqual(list(report["checked"]), ["use"])
        self.assertEqual(list(report["unknown"]), ["bad"])

    def test_first_error(self):
        text = source(512, tail=" && let v0=jobs[missing()]")
        with self.assertRaises(Error) as caught:
            Compiler(text).build(True)
        self.assertEqual(caught.exception.code, "E_TYPE")
        self.assertIn("shadowing v0", caught.exception.message)
