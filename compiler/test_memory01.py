"""Runtime and placement tests for the Nova 0.1 data stacks."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from nova01 import Compiler, Error

EX = Path(__file__).parent / "examples" / "v01"


class DataStackTests(unittest.TestCase):
    def run_c(self, src, probe, cap=4, static=False):
        comp = Compiler(src)
        code = comp.build(library=True)
        with tempfile.TemporaryDirectory() as d:
            cmd = ["cc", "-O2", "-std=c11", "-pedantic-errors"]
            if cap:
                cmd.append(f"-DNOVA_CAP={cap}")
            if static:
                cmd.append("-DNOVA_STATIC_STACKS")
            subprocess.run(
                cmd + ["-x", "c", "-", "-o", "app"],
                cwd=d,
                input=code
                + "\n#include <assert.h>\nint main(void){\n"
                + probe
                + "\n}\n",
                text=True,
                check=True,
            )
            subprocess.run(["./app"], cwd=d, check=True, timeout=10)
        return comp

    def test_large_stacks(self):
        src = (EX / "stacks.nova").read_text()
        c = self.run_c(src, "assert(fn_main()==0);", cap=None)
        self.assertEqual(c.info["main"]["placement"][-1]["above"], "left")

    def test_nested_exits(self):
        src = """fn exercise(early: bool) -> i32 {
    var a = Array<i32>()
    a.push(9)
    var i = 0
    loop {
        var b = Array<i32>()
        b.push(5)
        i = i+1
        if i < 50 { continue }
        if early {
            var c = Array<i32>()
            c.push(7)
            return c[0]
        }
        break
    }
    a.push(8)
    a.push(6)
    return a[0]+a[2]
}"""
        c = self.run_c(
            src,
            """
for(int i=0;i<100;i++){
    assert(fn_exercise(true)==7);
    assert(fn_exercise(false)==15);
    assert(lanes_Array_0_i32[0].top==0 && lanes_Array_0_i32[0].depth==0);
}""",
            3,
            True,
        )
        self.assertEqual(c.lanes["Array<i32>"], 1)
        self.assertEqual(
            [x["above"] for x in c.info["exercise"]["placement"]], [None, "a", "b"]
        )

    def test_distinct_while_growing(self):
        src = """fn run() -> i32 {
    var a=Array<i32>()
    if true {
        var b=Array<i32>()
        b.push(3)
        a.push(4)
        return a[0]+b[0]
    }
    return 0
}"""
        c = self.run_c(src, "assert(fn_run()==7);", 1)
        self.assertEqual(c.lanes["Array<i32>"], 2)

    def test_return_move_and_reuse(self):
        src = """fn build(x: i32) -> Array<i32> {
    var a=Array<i32>()
    a.push(x)
    return a
}
fn relay(a: Array<i32>) -> Array<i32> {
    let b=a
    return b
}
fn consume(a: Array<i32>) -> i32 {return a[0]}
fn run() -> i32 {
    let a=relay(build(2))
    let b=relay(build(5))
    build(9)
    return consume(a)+consume(b)
}"""
        self.run_c(
            src,
            """
for(int i=0;i<100;i++)assert(fn_run()==7);
Array_0_i32 v=fn_build(5);
int32_t *p=v.data;
Array_0_i32 result=fn_relay(v);
assert(result.data==p && p[0]==5);
leave_frame(&result.frame);
for(size_t i=0;i<sizeof lanes_Array_0_i32/sizeof(NStack);i++)
    assert(!lanes_Array_0_i32[i].depth);
""",
            1,
        )

    def test_reuse_pool_slot_and_owner(self):
        self.run_c(
            """fn create() -> Pool<i32> {
    var p=Pool<i32>()
    p.insert(1)
    return p
}
fn churn() -> bool {
    var p=create()
    let h=p.insert(3)
    let ok=p.remove(h)
    let k=p.insert(4)
    return ok && !p.has(h) && p.has(k)
}""",
            """
for(int i=0;i<100;i++)assert(fn_churn());
Pool_0_i32 p=fn_create();
NLink h=insert_Pool_0_i32(&p,5,"test");
leave_frame(&p.frame);
Pool_0_i32 q=fn_create();
NLink k=insert_Pool_0_i32(&q,6,"test");
assert(p.data==q.data && h.slot==k.slot && h.generation==k.generation);
assert(!has_Pool_0_i32(&q,h) && has_Pool_0_i32(&q,k));
leave_frame(&q.frame);""",
            2,
        )

    def test_scope_and_truncate(self):
        self.run_c(
            """fn run() -> i32 {
    var a=Array<i32>()
    a.push(1)
    a.push(2)
    a.push(3)
    a.remove(0)
    a.truncate(1)
    if true {
        var tmp=Array<i32>()
        tmp.push(8)
        tmp.push(9)
    }
    a.push(4)
    return a[0]+a[1]
}""",
            "assert(fn_run()==6);",
            3,
        )

    def test_moved_return_and_reaching_path(self):
        from test_reachable_moves01 import EARLY, LIMIT

        for static in (True, False):
            self.run_c(
                EARLY + LIMIT,
                """
for(int i=0;i<100;i++){
    assert(fn_read(true)==7 && fn_read(false)==5);
    assert(fn_limited(true,true)==11 && fn_limited(false,true)==13);
    for(size_t j=0;j<sizeof lanes_Array_0_i32/sizeof(NStack);j++)
        assert(!lanes_Array_0_i32[j].depth && !lanes_Array_0_i32[j].top);
}""",
                2,
                static,
            )
        self.run_c(LIMIT, "assert(fn_limited(false,true)==13);", 1)

    def test_borrow_paths_on_single_slot(self):
        from test_borrow_scope01 import ROW, NAME, LOCAL, BLOCK
        from test_borrow_exit01 import EARLY, LEAVE, NEXT

        src = ROW + NAME + LOCAL + BLOCK + EARLY
        src += LEAVE.replace("route(", "leave(") + NEXT.replace("route(", "next(")
        self.run_c(src, """
for (int i = 0; i < 10; ++i) {
    assert(fn_by_name() == 12 && fn_by_block(true) == 7);
    assert(fn_by_loop(i) == 9 * i);
    assert(fn_route(true, false) == 12 && fn_route(false, false) == 9);
    assert(fn_leave(true, false) == 17 && fn_leave(false, false) == 9);
    assert(fn_next(true, false) == 0 && fn_next(false, false) == 6);
    for (size_t j = 0; j < sizeof lanes_Array_0_Row / sizeof(NStack); ++j)
        assert(!lanes_Array_0_Row[j].depth && !lanes_Array_0_Row[j].top);
}
""", cap=1, static=True)

    def test_move_in_branch(self):
        self.run_c(
            """fn consume(a: Array<i32>) {}
fn test(flag: bool) {
    var v=Array<i32>()
    v.push(42)
    if flag {consume(v)}
}""",
            "for(int i=0;i<100;i++)fn_test(i%2);",
        )

    def test_no_escape(self):
        with self.assertRaisesRegex(Error, "E_ESCAPE"):
            Compiler("""fn bad() -> &i32 {
 var a=Array<i32>()
 a.push(1)
 return &a[0]
}""").build(True)
