"""Loop IR normalization, runtime guards and full-output differential tests."""

import os
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler, Error

HERE = Path(__file__).parent / "versus_c/loops"
WORK = (HERE / "work.nova").read_text()
OTHER = (HERE / "variants.nova").read_text()
BACKENDS = ("portable", "avx2", "auto")


def compile_ir(src, mode):
    c = Compiler(src, opt_ranges=True, loop_ir=mode)
    code = c.build(True)
    return {k: v.get("loop_ir") for k, v in c.info.items()}, code


def build(app, src, mode, probe, flags=()):
    plans, code = compile_ir(src, mode)
    args = ["cc", "-O2", "-std=c11", "-pedantic-errors", "-march=native", *flags]
    if os.getenv("LOOP_SANITIZE"):
        args += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    sp.run(
        [*args, "-x", "c", "-", "-o", app],
        text=True,
        input=code + "\n#include <assert.h>\n" + probe,
        check=True,
    )
    return plans


CHECK = r"""
int main(void) {
    for (size_t n=0;n<100;++n) {
        int32_t *buf=malloc((n+1)*4), *p=buf+1, *dst=malloc((n+1)*4);
        uint8_t *base=malloc(n+1), *s=base+1;
        Array_0_i32 a={.data=p,.len=n}, b={.data=dst+1,.len=n};
        for (unsigned m=0;m<256;++m) {
            size_t pos=n, count=0, lines=0, nl=n;
            int32_t best=0;
            for (size_t i=0;i<n;++i) {
                p[i]=(m>>(i%8))&1 ? (i%5==1?17:INT32_MAX-7) : INT32_MIN;
                s[i]=(m>>(i%8))&1 ? 10 : 120;
                if (p[i]==17 && pos==n) pos=i;
                if (s[i]==10 && nl==n) nl=i;
                lines+=s[i]==10;
                if (p[i]>best) best=p[i];
                count+=p[i]>=0;
                b.data[i]=-123;
            }
            assert(fn_first(&a)==pos && fn_peak(&a)==best && fn_count(&a)==count);
            assert(fn_newline((NString){s,n})==nl && fn_lines((NString){s,n})==lines);
            assert(fn_keep(&a,&b)==count);
            size_t j=0;
            for (size_t i=0;i<n;++i) if(p[i]>=0) assert(b.data[j++]==p[i]);
            for (;j<n;++j) assert(b.data[j]==-123);
            assert(fn_shift(&a,&b)==n);
            for (size_t i=0;i<n;++i) assert(b.data[i]==p[i]+7);
        }
        free(buf); free(dst); free(base);
    }
    return 0;
}
"""

TRAPS = r"""
int main(int argc, char **argv){
    int32_t x[40]={0}, out[40]={0};
    Array_0_i32 a={.data=x,.len=39}, b={.data=out,.len=39};
    int op=atoi(argv[1]);
    if (op==0) {
        for(int i=1;i<39;++i)x[i]=-1;
        b.len=1; assert(fn_keep(&a,&b)==1 && out[0]==0); return 0;
    }
    if (op==1) { b.len=2; fn_keep(&a,&b); }
    if (op==2) { b.len=3; x[15]=INT32_MAX; fn_shift(&a,&b); }
    if (op==3) { b.len=3; x[2]=INT32_MAX; fn_shift(&a,&b); }
    if (op>=4) { x[op-4]=INT32_MAX; fn_shift(&a,&b); }
    return 3;
}
"""


class LoopTests(unittest.TestCase):
    def test_normalize(self):
        ref, _ = compile_ir(WORK, "auto")
        self.assertEqual(
            [x["op"] for x in ref.values()],
            ["scan", "count", "filter", "map", "reduce", "scan", "count"],
        )
        for src in (WORK, OTHER):
            for mode in BACKENDS:
                self.assertEqual(compile_ir(src, mode)[0], ref)
            self.assertFalse(any(compile_ir(src, None)[0].values()))

    def test_rejections(self):
        for k, old, new in [
            ("count", "n = n + 1", "n = n + 2"),
            ("first", "xs[i] == 17", "xs[i + 1] == 17"),
            ("first", "return xs.len", "return 0"),
            ("peak", "if v > best { best = v }", "best = best + v"),
            ("keep", "dst[used] = v", "dst[i] = v"),
            ("keep", "let v = xs[i]", "let v = xs[i] + 1"),
            ("shift", "xs[i] + 7", "xs[i] * 2"),
            ("shift", "dst[i] = xs[i] + 7", "dst[i] = xs[i] + 7\ndst[i] = 0"),
            ("newline", "s.byte_len", "s.len"),
            ("lines", "s.byte(i) == 10", "s.byte(i) == 256"),
            ("lines", "total = total + 1", "total = total + 1 } else { total = 0"),
        ]:
            with self.subTest(k=k, new=new):
                self.assertIsNone(compile_ir(WORK.replace(old, new), "auto")[0][k])
        with self.assertRaises(Error):
            compile_ir(WORK.replace("dst[i] = xs[i] + 7", "xs[i] = xs[i] + 7"), "auto")

    def test_results(self):
        with tempfile.TemporaryDirectory() as d:
            app = Path(d) / "app"
            for src in (WORK, OTHER):
                for mode in (*BACKENDS, None):
                    build(app, src, mode, CHECK)
                    sp.run([app], check=True)
            build(app, WORK, "auto", CHECK, ["-U__AVX2__"])
            sp.run([app], check=True)

    def test_traps(self):
        with tempfile.TemporaryDirectory() as d:
            app = Path(d) / "app"
            for mode in (None, *BACKENDS):
                build(app, WORK, mode, TRAPS)
                errors = []
                for i in [0, 1, 2, 3, 4, 11, 12, 23, 35, 36, 42]:
                    p = sp.run([app, str(i)], check=False, cwd=d, capture_output=True)
                    if i == 0:
                        self.assertEqual(p.returncode, 0)
                    else:
                        self.assertNotEqual(p.returncode, 0)
                        self.assertIn(
                            b"index out of range" if i in (1, 2) else b"overflow",
                            p.stderr,
                        )
                    errors.append(p.stderr)
                if mode is None:
                    expected = errors
                else:
                    self.assertEqual(errors, expected)

    def test_comparison_matrix(self):
        # Use a nonzero boundary and bytes on both sides of 127/128.
        src = []
        checks = []
        for j, op in enumerate(("==", "!=", "<", ">", "<=", ">=")):
            src.append(f"""
fn f{j}(xs: &Array<i32>, dst: &mut Array<i32>) -> usize {{
    var k: usize = 0
    var i: usize = 0
    while i < xs.len {{
        if xs[i] {op} 127 {{
            dst[k] = xs[i]
            k = k + 1
        }}
        i = i + 1
    }}
    return k
}}
fn c{j}(xs: &Array<i32>) -> usize {{
    var k: usize = 0
    var i: usize = 0
    while i < xs.len {{
        if xs[i] {op} 127 {{ k = k + 1 }}
        i = i + 1
    }}
    return k
}}
fn b{j}(s: String) -> usize {{
    var pos: usize = 0
    var k: usize = 0
    while pos < s.byte_len {{
        if s.byte(pos) {op} 128 {{ k = k + 1 }}
        pos = pos + 1
    }}
    return k
}}
""")
            checks.append(f"""
    {{
        size_t count=0, bytes=0;
        size_t n=fn_f{j}(&a,&b);
        for (size_t i=0;i<129;i++) {{
            if (data[i] {op} 127) assert(out[count++]==data[i]);
            bytes+=s[i] {op} 128;
        }}
        assert(n==count && fn_c{j}(&a)==count);
        assert(fn_b{j}((NString){{s,129}})==bytes);
    }}""")
        src.append("""
fn minimum(xs: &Array<i32>) -> i32 {
    var best: i32 = 0
    var i: usize = 0
    while i < xs.len {
        if xs[i] <= best { best = xs[i] }
        i = i + 1
    }
    return best
}
""")
        main = (
            """int main(void) {
    uint8_t s[129]; int32_t data[129],out[129];
    Array_0_i32 a={.data=data,.len=129}, b={.data=out,.len=129};
    for(size_t i=0;i<129;i++) {
        data[i]=(int32_t[]){INT32_MIN,126,127,128,INT32_MAX}[i%5];
        s[i]=(uint8_t[]){0xc2,0x80,'z'}[i%3];
    }
    assert(fn_minimum(&a)==INT32_MIN);
    """
            + "".join(checks)
            + "return 0;}"
        )
        with tempfile.TemporaryDirectory() as d:
            app = Path(d) / "app"
            for mode in BACKENDS:
                plans = build(app, "".join(src), mode, main)
                self.assertTrue(all(plans.values()))
                sp.run([app], check=True)
