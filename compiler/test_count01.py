"""P1 only. Exercise the isolated proof and both paths of the stream lowering."""

import unittest

from nova01 import Compiler, Error
from test_effects01 import trapped
from test_native01 import execute
from versus_c.stream.measure import TASKS
from versus_c.count.proof import generate

SIMPLE = TASKS["simple"][0]
STEP = "count = count + 1"
PROBE = """
int main(void) {
    size_t input[] = {99, 0, 100, SIZE_MAX, 250, 251};
    Array_0_usize xs = {.data=input};
    for (size_t i=0; i<6; i++) {
        xs.data=input+i;
        size_t high=0, count=0, sum=0;
        for (size_t n=0; n<=6-i; n++) {
            xs.len=n;
            if (fn_summary(&xs)!=high+count+sum) abort();
            if (n==6-i) break;
            size_t k=input[i+n]%251;
            if (high<k) high=k;
            count+=k>=100;
            sum+=k;
        }
    }
    return 0;
}
"""


class ConditionalCount(unittest.TestCase):
    def test_single_site(self):
        for stream in (False, True):
            raw, _ = generate(SIMPLE, stream=stream, prove=False)
            code, sites = generate(SIMPLE, stream=stream)
            self.assertEqual(sites, [("summary", "15:37")])
            check = 'check(t26<=SIZE_MAX-((size_t)UINT64_C(1)),"overflow","15:37");'
            self.assertEqual(raw.count(check), 1 + stream)
            self.assertEqual(raw.replace(check, ""), code)
            for variant in (Compiler(SIMPLE).build(library=True), raw, code):
                execute("#define NOVA_CAP 6\n" + variant, PROBE)

    def test_refusals(self):
        for src in [
            SIMPLE.replace(STEP, STEP + "\n count = count + 1"),
            SIMPLE.replace(STEP, "while count < j { " + STEP + " }"),
            SIMPLE.replace(STEP, "if j > 0 { " + STEP + " }"),
            SIMPLE.replace(STEP, "count = count + 2"),
            SIMPLE.replace(STEP, STEP + "\n j = 0"),
            SIMPLE.replace("j < keys.len", "j <= keys.len"),
            SIMPLE.replace("j < keys.len", "j < hash"),
            SIMPLE.replace(STEP, "continue"),
            SIMPLE.replace("var j:", "count = 1\n var j:"),
            "fn touch(x: &mut usize) {}\n" + SIMPLE.replace(
                STEP, STEP + "\n touch(&mut count)"),
        ]:
            with self.subTest(src=src):
                self.assertEqual(generate(src), generate(src, prove=False))
        invalid = SIMPLE.replace(STEP, "let p = &mut count\n p = 1")
        for build in (lambda s: Compiler(s).build(library=True), generate):
            with self.assertRaisesRegex(Error, "reference rebinding unsupported"):
                build(invalid)

    def test_rename(self):
        src = SIMPLE.replace("count", "hits").replace("100", "9").replace("251", "19")
        self.assertEqual(len(generate(src)[1]), 1)

    def test_first_error(self):
        start = SIMPLE.replace("count: usize = 0", "count: usize = 18446744073709551614")
        conflict = SIMPLE.replace("hash + keys[j]", "hash / (keys[j] - 100)")
        for src, cap, first in [
            (start, 2, "15:37: Nova trap: overflow"),
            (start, 1, "6:9: Nova trap: stack capacity"),
            (conflict, 1, "6:9: Nova trap: stack capacity"),
            (conflict, 2, "16:16: Nova trap: zero divisor"),
        ]:
            call = "size_t a[]={100,100}; Array_0_usize xs={.data=a,.len=2}; fn_summary(&xs)"
            prefix = f"#define NOVA_CAP {cap}\n"
            expected = trapped(prefix + Compiler(src).build(library=True), call)
            self.assertEqual(expected, (-6, (first + "\n").encode()))
            for stream in (False, True):
                code, sites = generate(src, stream=stream)
                self.assertEqual(bool(sites), src == conflict)
                self.assertEqual(trapped(prefix + code, call), expected)
