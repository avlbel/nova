"""Checked loop selection and exact bounded AVX2 scans."""

import os
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler
from versus_c.csv import bench

SOURCE = bench.SOURCE.read_text()
PROBE = r"""
#include <assert.h>

static void compare(NString s) {
    Array_0_String a = open_Array_0_String(NULL, "a");
    Array_0_usize x = open_Array_0_usize(NULL, "x");
    Array_0_String b = open_Array_0_String(NULL, "b");
    Array_0_usize y = open_Array_0_usize(NULL, "y");
    bool ok = fn_csv_into(s, &a, &x);
    assert(ok == slow_csv_into(s, &b, &y));
    assert(a.len == b.len && x.len == y.len);
    assert(!memcmp(a.cuts, b.cuts, (a.len+1)*sizeof(*a.cuts)));
    assert(!memcmp(a.data, b.data, a.cuts[a.len]));
    assert(!memcmp(x.data, y.data, x.len*sizeof(*x.data)));
    assert(a.frame.stack->top == a.len+1 && a.bytes.stack->top == a.cuts[a.len]);
    leave_frame(&y.frame);
    leave_frame(&x.frame);
    text_close(&b);
    text_close(&a);
}

int main(void) {
    for (size_t n = 0; n <= 130; ++n) {
        size_t pad = n % 32;
        uint8_t *base = malloc(n+pad+1);
        uint8_t *p = base+pad+1;
        NString s = {p,n};
        memset(p,'x',n);
        compare(s);
        for(size_t j=0;j<n;++j) {
            for(size_t k=0;k<4;++k) {
                p[j]=(uint8_t[]){44,10,13,34}[k];
                compare(s);
            }
            p[j]='x';
            if(j>0) {
                p[0]=p[j]=34;
                compare(s);
                p[0]=p[j]='x';
            }
        }
        for(size_t i=0;i<n;++i)p[i]=i%2 ? 44 : 'a';
        compare(s);
#ifdef NOVA_SCAN_AVX2
        NMatches cache={0};
        for(size_t j=0;j<n+2;++j) {
            size_t i=(j*37)%(n+2), expected=i;
            while(expected<n && p[expected]!=44) ++expected;
            assert(scan_four(s,i,&cache,44,10,13,34)==expected);
            assert(scan_one(s,i,44)==expected);
        }
#endif
        free(base);
    }
    return 0;
}
"""


def compile_source(text):
    c = Compiler(text, opt_ranges=True, opt_scans=True)
    h = c.build(True)
    return c.info["csv_into"].get("byte_scans", []), h


class ScanTests(unittest.TestCase):
    def test_selection(self):
        plans, _ = compile_source(SOURCE)
        self.assertEqual([p["stops"] for p in plans], [[34], [44, 10, 13, 34]])
        self.assertNotIn("scan_four", Compiler(SOURCE, opt_ranges=True).build(True))
        self.assertNotIn("scan_four", Compiler(SOURCE, opt_scans=True).build(True))
        other = SOURCE.replace("== 44", "== 59").replace("!= 44", "!= 59")
        self.assertEqual(compile_source(other)[0][1]["stops"][0], 59)

    def test_reject(self):
        for old, new, count in [
            ("let n = text.byte_len", "var n = text.byte_len", 0),
            ("let n = text.byte_len", "let n = text.len", 0),
            ("if b == 34 { return false }", "if b == 34 { return true }", 1),
            (
                "if b == 34 { return false }",
                "if b == 34 { return false } else { i = i + 1 }",
                1,
            ),
            ("b == 44 || b == 10", "b == 13 || b == 10", 1),
            ("b == 44 || b == 10", "b == 256 || b == 10", 1),
            ("let b = text.byte(i)", "let b = text.byte(i + 1)", 1),
            ("!= 34 { i = i + 1 }", "!= 34 { i = i + 2 }", 1),
            ("!= 34 { i = i + 1 }", '!= 34 { fields.push("")\ni = i + 1 }', 1),
        ]:
            with self.subTest(new=new):
                self.assertEqual(
                    len(compile_source(SOURCE.replace(old, new))[0]), count
                )

    def test_bounds(self):
        _, h = compile_source(
            SOURCE + "\nfn extra() -> Array<usize> { return Array<usize>() }\n"
        )
        flags = ["-std=c11", "-O2", "-march=native", "-DNOVA_CAP=512"]
        if os.getenv("SCAN_SANITIZE"):
            flags += [
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-no-pie",
            ]
        with tempfile.TemporaryDirectory() as d:
            for extra in ([], ["-U__AVX2__"]):
                app = Path(d) / "app"
                sp.run(
                    ["cc", *flags, *extra, "-x", "c", "-", "-o", app],
                    text=True,
                    input=h + PROBE,
                    check=True,
                )
                sp.run([app], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
