"""Conditional accumulation is safe only when the scalar bound and the loop match."""
import unittest
from ir01 import optimize
from versus_c.calls.measure import source, MAX
from versus_c.sums.proof import generate


def body(value, start="0", extra="", step="1"):
    return f"""fn count(buf: &Array<usize>) -> usize {{
var n: usize = {start}
var k: usize = 0
while k < buf.len {{
let x = buf[k]
{extra}
n = n + ({value})
k = k + {step}
}}
return n
}}
"""


class SumGuardTests(unittest.TestCase):
    def test_limit_two(self):
        src = body("x % 9223372036854775808")
        slow = optimize(src)[0].build(True)
        c, sites = generate(src)
        self.assertEqual(sites["count"].limit, 2)
        self.assertIn("if (v_buf->len <= UINT64_C(2))", c)
        self.assertIn(slow.split("size_t fn_count(")[-1].split("{\n", 1)[1], c)

    def test_aliases_and_calls(self):
        for task in ("repeat", "same", "different"):
            c, sites = generate(source(task, "nova"))
            self.assertEqual(sites["summary"].upper, 78)
            self.assertEqual(sites["summary"].limit, MAX//78)
            self.assertEqual(c.count(',"overflow","11:17"'), 1)
        self.assertEqual(generate(body("x % 9"))[1]["count"].upper, 8)
        reverse = body("x % 9").replace("n + (x % 9)", "(x % 9) + n")
        self.assertEqual(generate(reverse)[1]["count"].upper, 8)

    def test_decline(self):
        programs = [body("x"), body("x % 7", start="1"), body("x % 7", step="2"),
                    body("x % 7", extra="n = n + 1"), body("x % 7", extra="k = k + 1"),
                    body("x % 7", extra="if x == 9 { return 0 }"),
                    body("(1 / x) % 7"), body("x % 7", extra="let z = 1 / x"),
                    body("x % 7").replace("return n", "return k")]
        for src in programs:
            with self.subTest(src=src):
                baseline = optimize(src)[0].build(True)
                self.assertEqual(generate(src), (baseline, {}))
