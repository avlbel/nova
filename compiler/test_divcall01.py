"""Control the private compiler experiment, including the neutral emission hooks."""
import unittest

from compiler01 import Compiler, Error
from versus_c.divcall.lower import MODES, Prepared, lower


HEADER = "fn get(x:usize,d:usize)->usize{return x%d}\n"
INIT = "let factor=limit%101+1"
STEP = "get(get(xs[i],factor),factor)"
TEXT = HEADER+"""fn run(xs:&Array<usize>,limit:usize)->usize {
    let factor=limit%101+1
    var i:usize=0
    var y=get(limit,factor)
    while i<xs.len {
        y=get(get(xs[i],factor),factor)
        i=i+1
    }
    return get(y,factor)
}
"""


class CopyTests(unittest.TestCase):
    def test_external_calls_and_clones(self):
        for mode in MODES[1:]:
            with self.subTest(mode=mode):
                ordinary = Compiler(TEXT)
                original = ordinary.build(True)
                variant = Prepared(TEXT,mode)
                code = variant.build(True)
                self.assertEqual(ordinary.info,variant.info)
                self.assertEqual(ordinary.lanes,variant.lanes)
                self.assertEqual(ordinary.serial,variant.serial)
                self.assertEqual(ordinary.done["get"],variant.done["get"])
                self.assertIn(ordinary.done["get"],code)
                self.assertNotEqual(original,code)
                plan = variant.decisions
                self.assertFalse(plan["get"]["applied"])
                self.assertEqual(plan["run"]["helpers"],["get"])
                self.assertEqual(plan["run"]["sites"],2)
                self.assertEqual(plan["run"]["interval"],[1,101])
                self.assertEqual(code.count("nv_flow_1_get("),3)
                specialised = variant.done["run"].split("#else")[0]
                self.assertEqual(specialised.count("fn_get("),2)
                if mode=="clone":
                    self.assertNotIn("flow_prepare(",specialised)
                    self.assertNotIn("flow_mod(",specialised)
                else:
                    self.assertEqual(specialised.count("flow_prepare("),1)
                    self.assertEqual(specialised.count("flow_mod("),1)
                    self.assertIn(ordinary.done["run"],code)
                    self.assertLess(specialised.index("flow_prepare("),specialised.index("for(;;)"))
                    self.assertLess(specialised.index("fn_get("),specialised.index("flow_prepare("))

    def test_unchanged(self):
        for text,reason in (
            (TEXT.replace(INIT,"var factor=limit%101+1"),"divisor"),
            (TEXT.replace(INIT,"let factor:usize=0"),"divisor"),
            (TEXT.replace(INIT,"let factor:usize=1"),"divisor"),
            (TEXT.replace(INIT,"let factor=limit%101"),"divisor"),
            (TEXT.replace(INIT,"let factor=limit"),"divisor"),
            (TEXT.replace(STEP,"get(xs[i],factor)"),"shared_divisor"),
            (TEXT.replace(STEP,"get(get(xs[i],factor+0),factor)"),"argument"),
            (TEXT.replace(INIT,INIT+"\n    let b=limit%13+1")
                 .replace(STEP,"get(get(xs[i],b),factor)"),"shared_divisor"),
            (TEXT.replace("return x%d","var a=Array<usize>()\nreturn x%d"),"shared_divisor"),
            (TEXT.replace("return x%d","return x/d"),"shared_divisor"),
            (TEXT.replace("return x%d","return x%(d+0)"),"shared_divisor"),
            (TEXT.replace("return x%d","while false {}\nreturn x%d"),"shared_divisor"),
            (TEXT.replace("while i","while false {}\nwhile i"),"loop"),
            (TEXT.replace("while i","if limit>0 { while i").replace("return get(y","}\nreturn get(y"),"loop"),
            ("fn other(x:usize)->usize{return x}\n"+TEXT.replace("return x%d","return other(x)%d"),
             "shared_divisor"),
            ("fn neg(x:i32,d:i32)->i32{return x%d}\n"+TEXT.replace(STEP,"xs[i]"),"shared_divisor"),
        ):
            with self.subTest(reason=reason,text=text):
                ordinary = Compiler(text).build(True)
                for mode in MODES[1:]:
                    code, decisions = lower(text,mode)
                    self.assertEqual(code,ordinary)
                    self.assertEqual(decisions["run"],dict(applied=False,reason=reason))

    def test_errors(self):
        for text in (TEXT.replace("x%d","get(x,d)"),TEXT.replace(INIT,"let factor=true"),
                     TEXT.replace("y=get(get","factor=1\ny=get(get"),
                     TEXT.replace(STEP,"get(xs[i])"),TEXT.replace("return x%d","return x%missing")):
            errors = []
            for mode in MODES:
                with self.assertRaises(Error) as caught:
                    lower(text,mode)
                exc = caught.exception
                errors.append((exc.code,exc.pos,str(exc)))
            self.assertEqual(len(set(errors)),1)

    def test_proven_helper(self):
        text = TEXT.replace("return x%d", "if d>0 {return x%d}\nreturn x%d")
        code,plan = lower(text)
        self.assertEqual(plan["run"]["sites"],4)
        self.assertEqual(code.count(" = flow_mod("),2)

    def test_two_callers(self):
        text = TEXT+TEXT[len(HEADER):].replace("fn run(","fn second(")
        code,plan = lower(text)
        self.assertTrue(plan["run"]["applied"] and plan["second"]["applied"])
        self.assertEqual(code.count("nv_flow_1_get("),3)
        self.assertEqual(code.count("nv_flow_2_get("),3)

    def test_explicit_void_and_no_marker(self):
        text = """fn h(x:usize,m:usize)->usize{return (x%m)%m}
fn work()->usize{
    var t:usize=1
    let m=t%3+2
    while t<3{t=h(t,m)+1}
    return t
}
"""
        for mode in MODES[1:]:
            code,plan = lower(text,mode)
            self.assertTrue(plan["work"]["applied"])
            self.assertNotIn("fn_work()",code)
            self.assertIn("size_t fn_work(void)",code)
            self.assertNotIn("FLOW_WIDE",code)

    def test_validate_entire_module_first(self):
        variant = Prepared(TEXT+"fn late()->usize{return false}", "scale")
        with self.assertRaises(Error):
            variant.build(True)
        self.assertEqual(variant.copies,0)
        self.assertEqual(variant.decisions,{})

    def test_condition_is_not_a_site(self):
        text = TEXT.replace(STEP,"get(xs[i],factor)").replace("while i<","while get(i,factor)<")
        code,plan = lower(text)
        self.assertEqual(plan["run"]["reason"],"shared_divisor")
        self.assertEqual(code,Compiler(text).build(True))
