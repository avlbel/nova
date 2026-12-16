"""Checked append-only String output and fallback paths."""

import unittest
from pathlib import Path

import test_ranges01
from nova01 import Compiler, Error

SOURCE = """fn make() -> Array<String> {
    return Array<String>()
}
fn second() -> Array<String> { return Array<String>() }
fn fill(dst: &mut Array<String>, part: String, n: usize) -> usize {
    var i: usize = 0
    while i < n {
        dst.push("")
        i = i + 1
        if i == 2 { continue }
        dst.append_last(part)
        if i == 3 { return dst.len }
    }
    return dst.len
}
fn add(dst: &mut Array<String>, s: String) {
    loop {
        dst.append_last(s)
        break
    }
}
"""


class WriterTests(unittest.TestCase):
    execute = test_ranges01.RangeTests.execute

    def test_selection(self):
        src = (Path(__file__).parent / "examples/v01/csv.nova").read_text()
        c = Compiler(src, opt_ranges=True)
        code = c.build()
        self.assertIn("return slow_csv_into", code)
        self.assertEqual(c.info["csv_into"]["text_writer"]["output"], "fields")
        self.assertNotIn("text_writer", c.info["parse_csv"])
        self.assertNotIn("NTextWriter", Compiler(src).build())

    def test_unsupported_uses(self):
        for line in [
            "dst.truncate(0)",
            "dst.remove(0)",
            "let x=dst[0]",
            'dst[0]="x"',
            "dst.push(dst[0])",
            "let p=&dst.len",
            "let q=Array<String>()",
            "let alias=dst",
        ]:
            with self.subTest(line=line):
                src = (
                    'fn f(dst: &mut Array<String>) {\nwhile false { dst.push("") }\n'
                    + line
                    + "\n}"
                )
                c = Compiler(src, opt_ranges=True)
                self.assertNotIn("NTextWriter", c.build(True))
        src = """fn f(a: &mut Array<String>, b: &mut Array<String>) {
    while false {
        a.push("a")
        b.push("b")
    }
}"""
        self.assertNotIn("NTextWriter", Compiler(src, opt_ranges=True).build(True))

    def test_borrow_checks_precede_optimization(self):
        src = """fn f(dst: &mut Array<String>) -> String {
    let v=dst[0]
    while true { dst.append_last("a") }
    return v
}"""
        with self.assertRaisesRegex(Error, "E_BORROW"):
            Compiler(src, opt_ranges=True).build(True)

    def test_capacity(self):
        self.execute(
            SOURCE,
            """
            Array_0_String a=fn_make();
            fn_add(&a, (NString){(const uint8_t*)"a",1});
        """,
            "append_last on empty array",
        )
        self.execute(
            SOURCE,
            """
            Array_0_String a=fn_make();
            uint8_t full[512]={0};
            fn_fill(&a,(NString){full,512},1);
            fn_add(&a,(NString){full,1});
        """,
            "stack capacity",
        )
        self.execute(
            SOURCE,
            """
            Array_0_String a=fn_make();
            for(size_t i=0;i<513;i++)fn_fill(&a,(NString){(const uint8_t*)"",0},1);
        """,
            "stack capacity",
        )

    def test_covered_frame(self):
        probe = """
            Array_0_String a=fn_make();
            Array_0_String b=open_Array_0_String(&a,"probe");
            assert(!text_writable(&a));
            assert(fn_fill(&a,(NString){(const uint8_t*)"",0},0)==0);
            assert(fn_fill(&b,(NString){(const uint8_t*)"abc",3},1)==1);
        """
        self.execute(
            SOURCE,
            probe + 'fn_fill(&a,(NString){(const uint8_t*)"x",1},1);',
            "covered stack frame",
        )
        self.execute(
            SOURCE,
            probe
            + """
            text_close(&b);
            assert(text_writable(&a));
            assert(fn_fill(&a,(NString){(const uint8_t*)"z",1},1)==1);
            text_close(&a);
        """,
        )

    def test_exact_copies(self):
        # Each allocation ends exactly at the input boundary for ASan.
        self.execute(
            SOURCE,
            """
            for (size_t len=0; len<=100; ++len) {
                uint8_t *p = malloc(len+1);
                for(size_t i=0;i<len;i++) p[i+1]=(uint8_t)(i%127);
                NString s={p+1,len};
                for(size_t n=0;n<6;n++) {
                    Array_0_String parent=fn_make();
                    text_push(&parent,(NString){(const uint8_t*)"!",1},"probe");
                    Array_0_String a=open_Array_0_String(&parent,"probe");
                    Array_0_String b=fn_second();
                    text_push(&a,s,"probe");
                    text_push(&b,s,"probe");
                    assert(fn_fill(&a,s,n)==slow_fill(&b,s,n));
                    fn_add(&a,s);
                    slow_add(&b,s);
                    assert(a.len==b.len);
                    assert(memcmp(a.cuts,b.cuts,(a.len+1)*4)==0);
                    assert(memcmp(a.data,b.data,a.cuts[a.len])==0);
                    assert(a.frame.stack->top==a.frame.mark+a.len+1);
                    assert(a.bytes.stack->top==a.bytes.mark+a.cuts[a.len]);
                    text_close(&b);
                    text_close(&a);
                    assert(parent.data[0]=='!' && parent.bytes.stack->top==1);
                    text_close(&parent);
                }
                free(p);
            }
        """,
        )
