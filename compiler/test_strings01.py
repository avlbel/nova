"""UTF-8 values, origin tracking, paired frames and guarded byte loops."""

import json
import random
import unittest
from pathlib import Path

import test_memory01
import test_nova01
from nova01 import Compiler

HERE = Path(__file__).parent
ROWS = 'var a = Array<String>()\na.push("abc")\n'
SUM = """fn sum(s: String, seed: usize) -> usize {
    var i: usize = 0
    var acc = seed
    while i < s.byte_len {
        acc = acc + s.byte(i)
        i = i + 1
    }
    return acc
}"""


class Strings(unittest.TestCase):
    execute = test_nova01.Test01.execute
    reject = test_nova01.Test01.reject
    run_c = test_memory01.DataStackTests.run_c

    def test_example(self):
        src = (HERE / "examples/v01/strings.nova").read_text()
        self.execute(src, cap=64)
        c = Compiler(src)
        c.build()
        self.assertEqual(c.info["first"]["returns_ref_from"], ["rows"])
        self.assertEqual(c.info["main"]["placement"][0]["layout"], "utf8+u32")

    def test_literals(self):
        self.execute(r"""fn literal() -> String { return "🪐" }
fn main() -> i32 {
    let a: String = "\u0000\n\"\\//\t"
    if a.len != 7 || a.byte(0) != 0 || a.byte(1) != 10 { return 1 }
    if a.slice(2, 6) != "\"\\//" { return 2 }
    if literal() != "\ud83e\ude90" || literal().len != 1 || literal().byte_len != 4 { return 3 }
    if "e\u0301" == "é" || "中".slice(1,1) != "" { return 4 }
    if "a\u0000b" == "a\u0000c" { return 5 }
    return 0
}""")
        for bad in [r'"\q"', r'"\ud800"', r'"\u110"', '"missing', '"a\nb"']:
            self.reject("fn bad() -> String { return " + bad + " }", "E_SYNTAX")

    def test_empty_view_pointer(self):
        for method in ("slice_bytes", "slice"):
            with self.subTest(method=method):
                self.run_c(
                    f"fn cut(s:String,i:usize)->String{{return s.{method}(i,i)}}",
                    """
                    NString zero = fn_cut((NString){NULL,0},0);
                    assert(!zero.data && !zero.len);
                    const uint8_t bytes[] = {42};
                    NString start = fn_cut((NString){bytes,0},0);
                    assert(start.data==bytes && !start.len);
                    NString end = fn_cut((NString){bytes,1},1);
                    assert(end.data==bytes+1 && !end.len);
                    """,
                )

    def test_unicode_slices(self):
        # Include every UTF-8 width, an embedded NUL and a combining mark.
        lines = []
        for i, text in enumerate(["", "a\0я中🌿e\u0301", "Москва 🌿"]):
            s = f"s{i}"
            lines.append(f"let {s} = {json.dumps(text)}")
            offsets = [len(text[:j].encode()) for j in range(len(text) + 1)]
            lines.append(f"if {s}.len != {len(text)} || {s}.byte_len != {offsets[-1]} {{ return 1 }}")
            for lo, start in enumerate(offsets):
                for hi in range(lo, len(offsets)):
                    expected = json.dumps(text[lo:hi])
                    lines.append(f"if {s}.slice({lo},{hi}) != {expected} {{ return 2 }}")
                    lines.append(f"if {s}.slice_bytes({start},{offsets[hi]}) != {expected} {{ return 3 }}")
        lines.append('if s2.slice_bytes(0,12).slice(1,3) != "ос" { return 4 }')
        lines.append('if s2.slice(7,8).byte_len != 4 { return 5 }')
        lines.append("return 0")
        self.execute(test_nova01.wrap("\n".join(lines)))

    def test_optimized_string_lengths(self):
        import test_ranges01

        # A scalar count is bounded by the byte length, but may be smaller.
        src = SUM.replace("s.byte_len", "s.len").replace("s.byte(i)", "1")
        test_ranges01.RangeTests.execute(self, src, """
            NString s={(const uint8_t*)"Москва 🌿",17};
            assert(fn_sum(s,0)==8);
            assert(fn_sum(s,0)==slow_sum(s,0));
        """)

    def test_type_errors(self):
        for body in [
            "a.push(3)",
            "a[0]=1",
            "let r=&a[0]",
            "let s: usize=a[0]",
            'let s = a[0] + "a"',
            "let s=a[0].byte(true)",
            "a[0].slice(0)",
            "let n=a.byte_len",
            "a[0].slice_bytes(0,true)",
            'let s="a"\nlet t=s[0]',
            "let s=Pool<String>()",
            "let s=Link<String>()",
            'var s="x"\ns="y"',
            'let a2: &String = "a"',
        ]:
            with self.subTest(body=body):
                self.reject("fn bad(){\n" + ROWS + body + "\n}", "E_(TYPE|MUT)")
        self.reject("struct Bad { value: String }", "invalid type")

    def test_escape(self):
        for src in [
            "fn bad(a: Array<String>) -> String { return a[0] }",
            "fn bad(a: Array<String>) -> String { return a[0].slice_bytes(0,1) }",
            "fn bad() -> String {\n" + ROWS + "return a[0].slice(0,1)\n}",
            """fn relay(s: String) -> String { return s }
fn choose(a: &Array<String>, b: bool) -> String {
    if b { return relay(a[0]) }
    return ""
}
fn bad() -> String {
"""
            + ROWS
            + "return choose(&a,true)\n}",
        ]:
            self.reject(src, "E_ESCAPE")

    def test_live_views(self):
        before = (
            """fn clear(a: &mut Array<String>) { a.truncate(0) }
fn pop(a: &mut Array<String>) -> usize {
    a.remove(0)
    return 0
}
fn reset(a: &mut Array<String>) -> String {
    clear(a)
    return ""
}
fn use(s: String, a: &mut Array<String>) { clear(a) }
fn bad(){
"""
            + ROWS
        )
        for body in [
            "let s=a[0]\na.remove(0)\nlet n=s.len",
            "let s=a[0].slice(1,2)\nlet b=s\na.truncate(0)\nlet n=b.len",
            "let s=a[0]\nlet b=a\nlet n=s.len",
            "let r=&mut a\nlet s=r[0]\nclear(r)\nlet n=s.len",
            "let res=a[0] == reset(&mut a)",
            "a[0].byte(pop(&mut a))",
            "a[0].slice(0,pop(&mut a))",
            "a[0].slice_bytes(0,pop(&mut a))",
            "let s=a[0].slice_bytes(0,1)\na.remove(0)\nlet n=s.byte_len",
            "use(a[0],&mut a)",
            "a[0]=a[0]",
            'let s=a[0]\na[1]="x"\nlet n=s.len',
            'var b=Array<String>()\nb.push("abc")\na[pop(&mut b)]=b[0]',
            "let s=a[0]\nloop {\nlet n=s.len\na.truncate(0)\n}",
        ]:
            with self.subTest(body=body):
                self.reject(before + body + "\n}", "E_BORROW")

    def test_append_and_last_use(self):
        self.execute("""fn from(s: String) -> String { return s.slice(0,2) }
fn main() -> i32 {
    var a=Array<String>()
    a.push("abc")
    let s=from(a[0])
    a.push(a[0])
    a.push(s)
    if a[1] != "abc" || s != a[2] { return 1 }
    var b=Array<String>()
    b.push(a[1])
    a.truncate(0)
    a.push("new")
    if b[0] != "abc" { return 2 }
    return 0
}""")

    def test_bounds_and_capacity(self):
        for body, msg in [
            ("let s=a[1]", "index out of range"),
            ("a[0].byte(3)", "index out of range"),
            ("a[0].slice(2,1)", "slice bounds"),
            ("a[0].slice(0,4)", "slice bounds"),
            ('"ки".slice_bytes(0,1)', "UTF-8 boundary"),
            ('"ки".slice_bytes(1,2)', "UTF-8 boundary"),
            ('"ки".slice_bytes(1,1)', "UTF-8 boundary"),
            ('"ки".slice_bytes(2,5)', "slice bounds"),
            ('"ки".slice(0,3)', "slice bounds"),
            ('"ки".slice(3,3)', "slice bounds"),
            ('"".slice(0,1)', "slice bounds"),
            ("a.truncate(2)", "truncate"),
            ('a[0]="12345"', "stack capacity"),
            ('a[1]=""', "index out of range"),
            ("a.remove(1)", "remove"),
            ('a.push("xy")', "stack capacity"),
            ('a.push("")\n' * 4, "stack capacity"),
        ]:
            with self.subTest(body=body):
                self.execute(test_nova01.wrap(ROWS + body + "\nreturn 0"), msg, cap=4)

    def test_replace(self):
        self.execute(
            """fn set(a: &mut Array<String>, x: String) {
    a[1] = x
}
fn main() -> i32 {
    var a=Array<String>()
    a.push("a")
    a.push("")
    a.push("c")
    set(&mut a,"猫")
    if a[1] != "猫" || a[2] != "c" {return 1}
    a[1]=""
    var b=Array<String>()
    b.push("xx")
    a[0]=b[0]
    b.truncate(0)
    if a[0]!="xx" || a[1]!="" || a[2]!="c" {return 2}
    return 0
}""",
            cap=5,
        )

    def test_paired_frames(self):
        src = """fn build() -> Array<String> {
    var a=Array<String>()
    a.push("a")
    return a
}
fn relay(a: Array<String>) -> Array<String> { return a }
fn run(early: bool) -> usize {
    build()
    var a=relay(build())
    var i=0
    loop {
        var b=Array<String>()
        b.push("xy")
        i=i+1
        if i < 10 { continue }
        if early { return b[0].len }
        break
    }
    a.push("bcd")
    return a[1].len
}"""
        for static in (True, False):
            comp = self.run_c(
                src,
                """
for (int i=0;i<100;i++){
    assert(fn_run(true)==2 && fn_run(false)==3);
    for (size_t j=0;j<NOVA_TEXT_LANES;j++) {
        assert(!text_bytes[j].top && !text_bytes[j].depth);
        assert(!text_cuts[j].top && !text_cuts[j].depth);
    }
}""",
                4,
                static,
            )
            self.assertEqual(comp.info["run"]["placement"][-1]["above"], "a")

    def test_random_mutations(self):
        rng = random.Random(144)
        rows = []
        code = ["var a=Array<String>()"]
        for _ in range(120):
            op = rng.randrange(5)
            if not rows or op < 2:
                s = rng.choice(["", "a", "🌿", "ю\0", "\t", "abc", "e\u0301"])
                rows.append(s)
                code.append(f"a.push({json.dumps(s)})")
            elif op == 4:
                i = rng.randrange(len(rows))
                rows[i] = rng.choice(["", "a", "🌿🌿", "ab"])
                code.append(f"a[{i}]={json.dumps(rows[i])}")
            elif op == 2:
                i = rng.randrange(len(rows))
                rows.pop(i)
                code.append(f"a.remove({i})")
            else:
                i = rng.randrange(len(rows) + 1)
                del rows[i:]
                code.append(f"a.truncate({i})")
            code.append(f"if a.len != {len(rows)} {{ return 1 }}")
            for i, s in enumerate(rows):
                code.append(f"if a[{i}] != {json.dumps(s)} {{ return 2 }}")
        self.execute(test_nova01.wrap("\n".join(code) + "\nreturn 0"), cap=128)

    def test_byte_bounds(self):
        import test_ranges01

        execute = test_ranges01.RangeTests.execute
        c = Compiler(SUM, opt_ranges=True)
        fast = c.build(True).split("size_t fn_sum(")[1]
        self.assertIn("index_of(", fast)
        self.assertNotIn('"overflow"', fast)
        self.assertEqual(c.info["sum"]["proved_arithmetic"], 2)
        execute(
            self,
            SUM,
            """
            uint8_t bytes[256];
            for (size_t n=0; n<256; ++n){
                bytes[n]=(uint8_t)n;
                NString s={bytes,n+1};
                assert(fn_sum(s,3)==slow_sum(s,3));
                assert(fn_sum(s,16777217)==slow_sum(s,16777217));
            }
        """,
        )
        execute(
            self, SUM, 'fn_sum((NString){(const uint8_t*)"a",1},SIZE_MAX);', "overflow"
        )
        execute(
            self,
            SUM.replace("byte(i)", "byte(i+1)"),
            'fn_sum((NString){(const uint8_t*)"a",1},0);',
            "index out of range",
        )
        for changed in [
            SUM.replace("i + 1", "i + 2"),
            SUM.replace("s.byte(i)", "acc"),
            SUM.replace("s.byte(i)", "s.slice(0,1).byte(0)"),
        ]:
            self.assertNotIn("slow_sum", Compiler(changed, opt_ranges=True).build(True))
