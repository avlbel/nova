"""Controls must change only the checked hot path."""

import unittest

from test_irfield01 import CLOCK, SHELF
from test_projection01 import generate
from versus_c.integration.capturepass import VARIANTS, generate as capture
from test_native01 import execute


class Capture(unittest.TestCase):
    def test_views(self):
        for text, key in ((SHELF, "classify"), (CLOCK, "split")):
            base, before = generate(text)
            for mode in VARIANTS:
                compiler, after = capture(text, mode)
                self.assertEqual(before, after)
                code = compiler.done[key]
                if mode == "project":
                    self.assertEqual(code, base.done[key])
                head, body = code.split("for (size_t nova_i=0;", 1)
                self.assertEqual("always_inline" in head, mode in ("force", "inline"))
                inputs = mode in ("inputs", "capture", "inline")
                lengths = mode in ("length", "capture", "inline")
                self.assertEqual("const size_t *nova_a" in head, inputs)
                self.assertEqual("const size_t nova_n" in head, lengths)
                hot, normal = body.split("\n}\n_Static_assert", 1)
                self.assertTrue(base.done[key].endswith(normal))
                self.assertEqual("->len" in hot, not lengths)
                self.assertEqual("->data" in hot, not inputs)

    def test_matching_suffixes(self):
        text = SHELF.replace("keys", "a").replace("bins", "longv_a")
        compiler, plans = capture(text)
        self.assertIn("classify", plans)
        execute(
            compiler.build(True),
            """
int main(void){
    size_t x[]={1}, y[]={1,1};
    S_Bin rows[]={{0},{SIZE_MAX}};
    Array_0_usize src={.len=1,.data=x},dst={.len=2,.data=y};
    Array_0_Bin b={.len=2,.data=rows};
    return fn_classify(&src,&b,&dst)!=2 || y[0]!=0 || y[1]!=SIZE_MAX/37 ||
           rows[0].f_location!=17 || rows[1].f_location!=SIZE_MAX;
}
""",
        )
