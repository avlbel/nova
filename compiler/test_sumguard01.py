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

    def test_native_boundaries_and_precedence(self):
        import os
        from pathlib import Path
        import signal
        import subprocess
        import tempfile
        from nova01 import Compiler

        driver = r"""
int main(void) {
    size_t items[8], n = 0;
    while (n < 8 && scanf("%zu", &items[n]) == 1) ++n;
    Array_0_usize a = {.data=items, .len=n};
    printf("%zu\n", fn_count(&a));
}
"""
        flags = []
        if os.getenv("LANE_SANITIZE"):
            flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        k = 1 << 63
        def abort(msg):
            return -signal.SIGABRT, "", msg+"\n"
        overflow = abort("7:5: Nova trap: overflow")
        zero = abort("6:9: Nova trap: zero divisor")
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d)/"run"
            for extra in ("", "let z = 1 / x"):
                src = body("x % 9223372036854775808", extra=extra)
                guarded, sites = generate(src)
                self.assertEqual(bool(sites), not extra)
                cases = [[], [MAX], [MAX, MAX], [MAX, MAX, 1], [1, 2, 3], [k, k+1, 1],
                         [MAX, MAX, MAX], [MAX, MAX, 2, 0], [MAX, MAX, 0, 2], [0, MAX, MAX, 2]]
                for variant in (Compiler(src).build(True), optimize(src)[0].build(True), guarded):
                    subprocess.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
                                   input=variant+driver, cwd=d, text=True, timeout=15, check=True)
                    for data in cases:
                        value = 0
                        for x in data:
                            if extra and x == 0:
                                expected = zero
                                break
                            value += x & (k-1)
                            if value > MAX:
                                expected = overflow
                                break
                        else:
                            expected = (0, f"{value}\n", "")
                        p = subprocess.run([exe], cwd=d, input=" ".join(map(str, data)),
                                           capture_output=True, text=True, timeout=5)
                        self.assertEqual((p.returncode, p.stdout, p.stderr), expected, (extra, data))
