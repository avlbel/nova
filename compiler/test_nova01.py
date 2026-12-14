"""Conformance and regression tests for the separate 0.1 frontend."""

import subprocess, tempfile, unittest, json, sys
from pathlib import Path
from nova01 import Compiler, Error

HERE = Path(__file__).parent
EX = HERE / "examples" / "v01"


def wrap(body):
    return "fn main() -> i32 {\n" + body + "\n}"


class Test01(unittest.TestCase):
    def execute(self, source, trap=None, cap=16):
        c = Compiler(source).build()
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "app"
            subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-O2",
                    "-pedantic-errors",
                    f"-DNOVA_CAP={cap}",
                    "-x",
                    "c",
                    "-",
                    "-o",
                    str(exe),
                ],
                input=c,
                text=True,
                check=True,
            )
            result = subprocess.run(
                [exe], cwd=d, capture_output=True, text=True, timeout=4
            )
            if trap:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(trap, result.stderr)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)

    def reject(self, src, msg):
        with self.assertRaisesRegex(Error, msg):
            Compiler(src).build(True)

    def test_examples(self):
        for name in ["compact", "cycle"]:
            self.execute((EX / (name + ".nova")).read_text())

    def test_filter(self):
        src = (EX / "compact.nova").read_text().split("fn main")[0]
        self.execute(src + wrap("""var a = Array<Item>()
if compact(&mut a) != 0 { return 1 }
a.push(Item { id: 8, stock: -1 })
if compact(&mut a) != 0 { return 2 }
return 0"""))

    def test_types(self):
        self.reject(
            wrap("let a: usize = 0\nlet b: i32 = 1\nlet c = a + b\nreturn 0"),
            "expected usize",
        )
        self.reject(wrap("let a = 1\na = 2\nreturn a"), "immutable")
        self.reject(wrap("return true"), "expected i32")
        self.reject(wrap("return 2147483648"), "range")
        self.reject(wrap("if true { return 1 }"), "missing return")

    def test_traps(self):
        for expr, trap in [
            ("a + 1", "overflow"),
            ("a * 2", "overflow"),
            ("(-2147483648) / (a - a - 1)", "overflow"),
            ("1 % (a-a)", "zero divisor"),
        ]:
            self.execute(wrap("let a = 2147483647\nreturn " + expr), trap)
        self.execute(wrap("var u: usize = 0\nu = u - 1\nreturn 0"), "overflow")

    def test_bounds(self):
        self.execute(wrap("let a = Array<i32>()\nreturn a[a.len]"), "index")
        self.execute(
            wrap(
                "let a = Array<i32>()\nif false && a[a.len] > 0 { return 1 }\nreturn 0"
            )
        )
        self.execute(
            wrap("var a = Array<i32>()\na.push(1)\na.push(2)\nreturn 0"), "capacity", 1
        )

    def test_borrows(self):
        s = "var a = Array<i32>()\na.push(42)\nlet r = &a[0]\na.push(9)\n"
        self.execute(wrap(s + "let x = r\nlet y = a[1]\nreturn y-9"))
        s = "struct S { x: i32 }\n" + wrap("""var a = Array<S>()
a.push(S { x: 42 })
let r = &a[0]
a.push(S { x: 0 })
let y = r.x
a.remove(0)
return y-42""")
        self.execute(s)
        self.reject(
            s.replace("let y = r.x\na.remove(0)", "a.remove(0)\nlet y = r.x"),
            "E_BORROW",
        )
        self.reject("fn bad() -> &i32 {\nlet x = 1\nreturn &x\n}", "E_ESCAPE")

    def test_choose(self):
        s = (EX / "choose.nova").read_text()
        c = Compiler(s)
        c.build(True)
        self.assertEqual(c.info["choose"]["returns_ref_from"], ["a", "b"])
        for k in ("a", "b"):
            self.reject(
                s
                + wrap(
                    "var a=Item {id: 1}\nvar b=Item {id: 2}\nlet r=choose(&a,&b,true)\n"
                    + k
                    + ".id=3\nreturn r.id"
                ),
                "E_BORROW",
            )

    def test_moves(self):
        self.reject(wrap("let a=Array<i32>()\nlet b=a\nlet c=a\nreturn 0"), "E_MOVE")
        self.reject(
            wrap("var a=Array<i32>()\nif true { let b=a }\na.push(1)\nreturn 0"),
            "E_MOVE",
        )

    def test_cross_pool(self):
        self.execute(
            """fn make() -> Link<i32> {
 var p=Pool<i32>()
 return p.insert(3)
}
"""
            + wrap("""let old=make()
var a=Pool<i32>()
var b=Pool<i32>()
let h=a.insert(4)
b.insert(5)
if b.has(h) || b.has(old) || b.has(Link<i32>()) { return 1 }
if a.remove(h) && !a.has(h) { return 0 }
return 2""")
        )
        self.execute(
            wrap("let a=Pool<i32>()\na.get(Link<i32>())\nreturn 0"), "invalid link"
        )

    def test_loop(self):
        self.execute(wrap("""var a=Array<i32>()
var b=Array<i32>()
var i=0
loop {
    i=i+1
    if i==2 { continue }
    var tmp=Array<i32>()
    tmp.push(i)
    a.push(tmp[0])
    b.push(-i)
    if i==10 { break }
}
return a[1]+b[1]"""))

    def test_order(self):
        self.execute("""fn bump(a: &mut Array<i32>) -> usize {
 let n=a.len
 a.push(3)
 return n
}
fn ok(x: usize, y: usize) -> bool { return x==0 && y==1 }
""" + wrap("var a=Array<i32>()\nif ok(bump(&mut a),bump(&mut a)) {return 0}\nreturn 1"))

    def test_diagnostics(self):
        self.reject(wrap("return main()"), "E_CYCLE")
        self.reject(wrap("return unknown()"), "unknown function")
        self.reject("fn @main() {}", "E_SYNTAX")
        self.reject("struct X { x: X }", "recursive value")

    def test_cli(self):
        cmd = [sys.executable, str(HERE / "nova01.py"), str(EX / "cycle.nova")]
        with tempfile.TemporaryDirectory() as d:
            for opt in ("--check", "--inspect", "--emit-c"):
                result = subprocess.check_output(cmd + [opt], cwd=d, text=True)
                if opt == "--inspect":
                    self.assertIn("cycle", json.loads(result))
                if opt == "--emit-c":
                    self.assertIn("fn_cycle", result)
            subprocess.run(cmd, cwd=d, check=True)
            subprocess.run(["./a.out"], cwd=d, check=True)

    def test_disjoint(self):
        both = """struct Pair {
 x: i32
 y: i32
}
fn touch(a: &mut i32,b: &mut i32) {}
"""
        self.execute(
            both + wrap("var t=Pair {x: 1,y: 2}\ntouch(&mut t.x,&mut t.y)\nreturn 0")
        )
        self.reject(
            both + wrap("var t=Pair {x: 1,y: 2}\ntouch(&mut t.x,&mut t.x)\nreturn 0"),
            "E_BORROW",
        )
        self.execute(
            both
            + wrap(
                "var a=Array<i32>()\na.push(1)\na.push(2)\ntouch(&mut a[0],&mut a[1])\nreturn 0"
            )
        )

    def test_return_array(self):
        self.execute("""fn make(x: i32) -> Array<i32> {
 var a=Array<i32>()
 a.push(x)
 return a
}
""" + wrap("let a=make(3)\nlet b=make(4)\nreturn a[0]+b[0]-7"))

    def test_escaped_result(self):
        self.reject(
            """fn pick(a: &i32) -> &i32 { return a }
fn escape() -> &i32 {
 var a=Array<i32>()
 a.push(2)
 return pick(&a[0])
}
""",
            "E_ESCAPE",
        )

    def test_effects(self):
        c = Compiler((EX / "compact.nova").read_text())
        c.build()
        self.assertEqual(c.info["compact"]["writes"], ["items"])
        self.assertTrue(c.info["compact"]["may_trap"])

    def test_links_in_array(self):
        self.execute(wrap("""var p=Pool<i32>()
var ids=Array<Link<i32>>()
ids.push(p.insert(7))
if p.has(ids[0]) {return 0}
return 1"""))

    def test_empty_and_foreign(self):
        self.execute(wrap("""var p=Pool<i32>()
if p.has(Link<i32>()) {return 1}
return 0"""))

    def test_unrelated_fields(self):
        self.execute(
            """struct R {
 x: i32
 y: i32
}
"""
            + wrap("""var v=R {x: 1,y: 2}
let r=&v.x
v.y=3
let s=r
return 0""")
        )
