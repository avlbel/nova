"""P2.2 changes a local declaration only on the filtered fast path."""
import unittest

from nova01 import Compiler
from test_effects01 import trapped
from test_flow01 import FLIGHT_CALL
from test_native01 import execute
from versus_c.forward.variants import FILTERS, TASKS, headers, initialize


class Forward(unittest.TestCase):
    def test_scope(self):
        for task in TASKS:
            modes = dict(headers(task))
            if task in FILTERS or task == "flights":
                for mode in ("zero", "zero_bound") if task in FILTERS else ("zero",):
                    code = modes[mode]
                    self.assertEqual(code.count("forwarded={0};"), 1)
                    self.assertEqual(code.replace("forwarded={0};", "forwarded;"),
                                     modes[mode.replace("zero", "stream")])
            else:
                self.assertEqual(initialize(modes["stream"]), modes["stream"])
            self.assertEqual(initialize(modes["ir"]), modes["ir"])

    def test_counts(self):
        for task, typ, ctype, values, want in [
            ("sign", "i32", "int32_t", "INT32_MIN,0,1,INT32_MAX", [0,0,1,2]),
            ("range", "i32", "int32_t", "INT32_MIN,0,6,7", [0,1,2,2]),
            ("wide", "usize", "size_t", "3,4,10,SIZE_MAX", [0,1,2,2]),
            ("cells", "Cell", "S_Cell", "{3,8},{4,7},{4,8},{SIZE_MAX,9}", [0,0,1,2]),
        ]:
            with self.subTest(task=task):
                code = dict(headers(task))["zero_bound"]
                execute("#define NOVA_CAP 4\n" + code, f"""
int main(void){{
    {ctype} data[]={{ {values} }};
    size_t answers[]={{0,{','.join(map(str,want))}}};
    Array_0_{typ} xs={{.data=data}};
    for(size_t n=0;n<=4;n++){{
        xs.len=n;
        if(fn_count(&xs)!=answers[n])abort();
    }}
    return 0;
}}""")

    def test_capacity(self):
        for mode in ("zero", "zero_bound"):
            code = dict(headers("sign"))[mode]
            execute("#define NOVA_CAP 2\n" + code, """
int main(void){
    int32_t data[]={1,1,0,0};
    Array_0_i32 xs={.data=data,.len=2};
    if(fn_count(&xs)!=2)abort();
    xs.len=4;
    if(fn_count(&xs)!=2)abort();
    data[0]=data[1]=0;
    if(fn_count(&xs)!=0)abort();
    return 0;
}""")
            self.compare_trap("sign", code, 2, """
int32_t data[]={1,-1,1};
Array_0_i32 xs={.data=data,.len=3};
fn_count(&xs)""", b"stack capacity")

    def compare_trap(self, task, code, cap, call, reason):
        prefix = f"#define NOVA_CAP {cap}\n"
        expected = trapped(prefix + Compiler(TASKS[task][0]).build(True), call)
        self.assertLess(expected[0], 0)
        self.assertIn(reason, expected[1])
        self.assertEqual(trapped(prefix + code, call), expected)

    def test_priority(self):
        code = dict(headers("flights"))["zero"]
        for cap, call, reason in [
            (2, FLIGHT_CALL, b"stack capacity"),
            (3, FLIGHT_CALL, b"index out of range"),
            (2, FLIGHT_CALL.replace("0,1000", "0,100"), b"index out of range"),
            (3, FLIGHT_CALL.replace("24,1000", "0,SIZE_MAX"), b"overflow"),
        ]:
            self.compare_trap("flights", code, cap, call, reason)
