"""Private direct calls and checked unsigned remainder use already evaluated operands."""
import unittest
from compiler01 import Compiler, Function


class Trace(Function):
    def checked_remainder(self, x, a, b, lhs, rhs):
        self.comp.events.append(("remainder",x.pos,a,b,lhs,rhs,self.lines[-1]))
        return super().checked_remainder(x,a,b,lhs,rhs)

    def direct_call(self, x, name, actual):
        self.comp.events.append(("call",x.pos,name,actual))
        return super().direct_call(x,name,actual)


class Observe(Compiler):
    def checked_function(self,k,params,ret,body):
        f = Trace(self,k,params,ret)
        assert f.block(body,set())
        return f


class EmitSites(unittest.TestCase):
    def test_sites(self):
        text = """fn delta(x:usize)->usize{return x-1}
fn use(x:usize,y:usize)->usize{return delta(x)%delta(y)}
fn literal(x:usize)->usize{return x%0}
fn positive(x:usize)->usize{return x%7}
fn quotient(x:usize,y:usize)->usize{return x/y}
fn signed(x:i32,y:i32)->i32{return x%y}
"""
        observer = Observe(text)
        observer.events = []
        ordinary = Compiler(text)
        self.assertEqual(observer.build(True),ordinary.build(True))
        self.assertEqual(observer.info,ordinary.info)
        self.assertEqual([e[0] for e in observer.events],["call","call","remainder"])
        left,right,mod = observer.events
        self.assertEqual((left[2],right[2]),("delta","delta"))
        self.assertIsInstance(left[3],tuple)
        self.assertNotEqual(left[3],right[3])
        self.assertNotEqual(mod[2],mod[3])
        self.assertEqual(mod[5][0],0)
        self.assertEqual(mod[-1],f'check({mod[3]}!=0,"zero divisor","{mod[1]}");')
