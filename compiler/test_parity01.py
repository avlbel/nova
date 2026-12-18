"""Conformance of the existing selectors and general analysis on a fixed pair."""
import unittest

from ir01 import optimize
from lookup01 import select
from nova01 import Compiler
from test_effects01 import trapped
from test_native01 import execute
from test_propagate01 import report_call
from versus_c.ir_fusion.cases import cases, rejected
from versus_c.parity.samples import competition, mutations, replay


class Parity(unittest.TestCase):
    def test_choice(self):
        for first, filtered, expected in [
            (True, True, ("ids", "bits")),
            (False, True, ("ids", "ids")),
            (True, False, ("bits", "bits")),
        ]:
            src = competition(first, filtered)
            narrow, graphs = optimize(src, fuse_lookup=True)
            general, other = optimize(src, stream=True)
            self.assertEqual((select(graphs["report"])[2].buffer.tag,
                              other["report"].pipeline[2].buffer.tag), expected)
            self.assertEqual(narrow.build(True), replay(src, narrow, graphs))
            self.assertEqual(narrow.build(True) == general.build(True), expected[0] == expected[1])
            for compiler in (narrow, general):
                execute(compiler.build(True), """
int main(void){
    size_t x[257], w[194], expected=0;
    for(size_t i=0;i<194;i++) w[i]=i+1;
    Array_0_usize xs={.data=x}, table={.data=w,.len=194};
    for(size_t i=0;i<=257;i++){
        xs.len=i;
        if(fn_report(&xs,&table)!=expected) abort();
        if(i==257) break;
        x[i]=i==0 ? SIZE_MAX : i*1031;
        expected+=3*(x[i]%65)+2+(x[i]&1);
    }
    return 0;
}""")

    def test_priority(self):
        src = competition()
        # Independent root arrays have separate lanes. The first failing
        # push moves to the second loop when the first filter accepts less.
        for cap, events, reason in [
            (2, "129,129,129", b"18:37: Nova trap: stack capacity"),
            (2, "129,64,64", b"30:13: Nova trap: stack capacity"),
            (3, "129,129,129", b"36:19: Nova trap: overflow"),
        ]:
            call = report_call(3, 194, events=events, weight="SIZE_MAX")
            prefix = f"#define NOVA_CAP {cap}\n"
            expected = trapped(prefix + Compiler(src).build(True), call)
            self.assertLess(expected[0], 0)
            self.assertEqual(reason + b'\n', expected[1])
            for flag in ("fuse_lookup", "stream"):
                actual = optimize(src, **{flag: True})[0].build(True)
                self.assertEqual(expected, trapped(prefix + actual, call))
        # One odd event and three table entries fit their respective lanes.
        for flag in ("fuse_lookup", "stream"):
            code = optimize(src, **{flag: True})[0].build(True)
            execute("#define NOVA_CAP 3\n" + code, """
int main(void){
    size_t x[]={129,64,64}, w[194]={0};
    w[193]=7;
    Array_0_usize xs={.data=x,.len=3}, table={.data=w,.len=194};
    if(fn_report(&xs,&table)!=22) abort();
    return 0;
}""")

    def test_variants(self):
        for name, src in cases():
            for flags in ({}, {"pack": False}, {"budget": 0}):
                with self.subTest(case=name, flags=flags):
                    c, graphs = optimize(src, fuse_lookup=True, **flags)
                    other, _ = optimize(src, stream=True, **flags)
                    self.assertEqual(c.build(True), replay(src, c, graphs))
                    if c.trace["report"]["fused"]:
                        self.assertEqual(c.build(True), other.build(True))

    def test_refusals(self):
        for name, src in (*rejected(), *mutations()):
            with self.subTest(case=name):
                self.assertFalse(optimize(src, fuse_lookup=True)[0].trace["report"]["fused"])
                self.assertEqual(optimize(src, stream=True)[0].trace["report"]["fused"],
                                 name in ("short_table", "mutable_table", "repeat"))

    def test_declined_results(self):
        # Independent arithmetic for events [1,3,1]. Encoded slots [4,10,4]
        # have weights [5,11,5]. The divergent helper terminates on this input.
        answers = {
            "extra_use": 24, "borrow": 24, "stride": 10, "early_stop": 21,
            "reset": 16, "first_counter_dependency": 8, "possible_trap": 582,
            "divergence": 18, "short_table": 21, "mutable_table": 21,
            "between": 0, "nonzero_start": 16, "preexisting_elements": 23,
            "repeat": 36, "reverse": 21, "recurrence": 0, "conditional_end": 21,
            "consumer_break": 16,
        }
        for name, src in (*rejected(), *mutations()):
            with self.subTest(case=name):
                compilers = [Compiler(src), optimize(src, fuse_lookup=True)[0],
                             optimize(src, stream=True)[0]]
                outputs = list(dict.fromkeys(c.build(True) for c in compilers))
                if name == "offset":
                    call = report_call(3, 194, events="1,3,1")
                    before = trapped(outputs[0], call)
                    self.assertLess(before[0], 0)
                    self.assertIn(b"index out of range", before[1])
                    for code in outputs[1:]:
                        self.assertEqual(before, trapped(code, call))
                    continue
                for code in outputs:
                    execute(code, """
int main(void){
    size_t x[]={1,3,1}, w[194];
    for(size_t i=0;i<194;i++) w[i]=i+1;
    Array_0_usize xs={.data=x,.len=3}, table={.data=w,.len=194};
    if(fn_report(&xs,&table)!=EXPECTED) abort();
    return 0;
}""".replace("EXPECTED", str(answers[name])))
