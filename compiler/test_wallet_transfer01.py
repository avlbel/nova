"""Private Wallet C11 variants. Keep the public compiler interpreter independent."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "trials/retry/forms"


class Transfer(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable, "-BS", "-c", "import wallet_lab\n"+script], cwd=HERE,
                   text=True, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_orders_and_control(self):
        self.invoke("""
from collections import Counter
from study import schedule, SEEDS, COUNT
from analyze import decisions
a = list(schedule(SEEDS[0]))
assert a != list(schedule(SEEDS[1]))
assert len(a)==6912
assert set(Counter(r[2:] for r in a).values()) == {COUNT//2}
items=[dict(name='clone',from_block=0,cc=cc,to_stock=0.5,worst=1.1,second=1.1,peak=32768,size=1.5)
       for cc in ("gcc","clang")]
assert decisions(items,{"self":True})["clone"]["candidate"]
assert not decisions(items,{"self":False})["clone"]["candidate"]
items[0]["second"]+=0.0001
assert not decisions(items,{"self":True})["clone"]["candidate"]
""")

    def test_only_local_updates(self):
        self.invoke("""
from slot_tests import program
from slot_update import SlotCompiler
from compiler01 import Compiler
baseline=Compiler(program,opt_ranges=True)
baseline.build(library=True)
c=SlotCompiler(program,opt_ranges=True)
c.build(library=True)
assert set(c.slots)=={"field","replace","two","use","fail","ordered"}
assert c.snapshots["use"]==1 and c.snapshots["ordered"]==1
for key in ("inspect","change","borrow","reference"):
    assert c.done[key]==baseline.done[key]
""")

    def test_bounded_call_graph(self):
        self.invoke("""
from carry_calls import emit
src = '''struct S { a: usize
b: usize
c: usize }
fn add(x:S)->S { var y=x
y.a=x.a+1
return y }
fn run(s:S, n:usize)->S {
    var v=s
    var i:usize=0
    while i<n {
        v=add(v)
        i=i+1
    }
    return v
}'''
base=emit(src, mode='base')
assert emit(src,limit=1)==base and emit(src,budget=1)==base
assert emit(src.replace("v=add(v)", "v=add(s)"))[1]=={}
code,plan=emit(src)
assert "run" in plan and "add" in plan["run"] and "nv_transfer_add(" in code
# The bounded clone currently affects all calls from an owner, including after the loop.
two=src.replace("    return v", "    return add(v)")
assert emit(two)[0].count("nv_transfer_add(")==3
""")

    def test_skip_optional_pass_on_depth_limit(self):
        self.invoke("""
from unittest.mock import patch
from compiler01 import Compiler
from slot_update import SlotCompiler, Slot
src = "struct R { x: usize }\\nfn view(a: R) -> usize { return a.x" + " + 1" * 280 + " }"
baseline = Compiler(src, opt_ranges=True).build(library=True)
with patch.object(Slot, "code", side_effect=RecursionError):
    assert SlotCompiler(src,opt_ranges=True).build(library=True) == baseline
c = SlotCompiler(src,opt_ranges=True)
out = c.build(library=True)
assert "view" in c.slots or out == baseline
""")
