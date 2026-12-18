"""P2.1: standalone proof and the two lowering paths of a checked consumer."""

import unittest
from pathlib import Path

from ir01 import optimize
from nova01 import Compiler
from test_effects01 import trapped
from test_native01 import execute
from versus_c.count.proof import generate as p1
from versus_c.stream.measure import TASKS
from versus_c.bounds.proof import generate
from versus_c.bounds.samples import pair

LOOPS = Path(__file__).parent / "versus_c/loops"


class Bounds(unittest.TestCase):
    def test_existing(self):
        for file in ("work.nova", "variants.nova"):
            src = (LOOPS / file).read_text()
            self.assertEqual(p1(src)[1], [])
            code, sites = generate(src)
            self.assertEqual([name for name, pos in sites], ["count", "keep", "lines"])
            for name, pos in sites:
                self.assertNotIn(f'"overflow","{pos}"', code)
            for variant in (Compiler(src).build(True), p1(src)[0], code):
                execute(variant, """
int main(void) {
    int32_t x[]={INT32_MIN,0,1,-1,INT32_MAX}, y[5];
    uint8_t bytes[]={65,10,10,66,10};
    for(size_t n=0;n<=5;++n){
        Array_0_i32 a={.data=x,.len=n}, b={.data=y,.len=n};
        for(size_t i=0;i<5;i++) y[i]=-7;
        size_t used=fn_keep(&a,&b), expected=0;
        for(size_t i=0;i<n;i++) if(x[i]>=0 && y[expected++]!=x[i]) abort();
        if(used!=expected || fn_count(&a)!=expected) abort();
        for(size_t i=used;i<5;i++) if(y[i]!=-7) abort();
        if(fn_lines((NString){bytes,n})!=expected) abort();
    }
    return 0;
}
""")

    def test_pairs(self):
        for filtered in (False, True):
            src = pair(filtered)
            for stream in (False, True):
                code, sites = generate(src, stream=stream)
                self.assertEqual(len(sites), 1)
                self.assertEqual("forwarded=" in code, stream)
                self.assertEqual("if(sent)" in code, stream and filtered)
                self.assertEqual(bool(p1(src, stream=stream)[1]), not filtered)
                for header in (Compiler(src).build(True), p1(src, stream=stream)[0], code):
                    execute("#define NOVA_CAP 5\n" + header, """
int main(void) {
    int32_t x[]={0,0,1,-1,0,2,0,0};
    Array_0_i32 a={.data=x};
    size_t expected=0;
    for(size_t n=0;n<=LIMIT;n++){
        a.len=n;
        if(fn_count(&a)!=expected) abort();
        if(n<LIMIT) expected+=x[n]>=LOW;
    }
    return 0;
}
""".replace("LIMIT", "8" if filtered else "5").replace("LOW", str(int(filtered))))

    def test_p1(self):
        for task in ("simple", "summary"):
            for stream in (False, True):
                src = TASKS[task][0]
                self.assertEqual(generate(src, stream=stream), p1(src, stream=stream))

    def test_exclusive(self):
        src = pair(True).replace("if buf[j] >= 0 { hits = hits + 1 }",
            """if buf[j] >= 0 {
            if buf[j] > 4 { hits = 1 + hits }
        } else { hits = hits + 1 }""")
        for stream in (False, True):
            code, sites = generate(src, stream=stream)
            self.assertEqual(len(sites), 2)
            execute(code, """int main(void) {
                int32_t x[]={0,4,5,-1,0,6};
                Array_0_i32 a={.data=x,.len=6};
                if(fn_count(&a)!=3) abort();
                return 0;
            }""")

    def test_reject(self):
        src = pair(False)
        update = "hits = hits + 1"
        for bad in [
            src.replace("hits: usize = 0", "hits: usize = 1"),
            src.replace("while j", "hits = 7\n while j"),
            src.replace("j <", "j <="),
            src.replace("j = j + 1", "j = j + 2"),
            src.replace(update, update + "\n j = 0"),
            src.replace(update, update + "\n hits = 2"),
            src.replace(update, update + "\n " + update),
            src.replace(update, update + "\n continue"),
            src.replace(update, "while hits < j { " + update + " }"),
            src.replace("j = j + 1", "if j > 1 { " + update + " }\n j = j + 1"),
            src.replace("while j", "let p = &mut hits\n while j"),
            "fn touch(x: &mut usize) {}\n" + src.replace(update, "touch(&mut hits)\n " + update),
        ]:
            with self.subTest(src=bad):
                for stream in (False, True):
                    raw = optimize(bad, stream=stream)[0].build(True)
                    self.assertEqual(generate(bad, stream=stream), (raw, []))

    def test_errors(self):
        # The producer's second push competes with the first consumer trap.
        call = "int32_t x[]={1,1}; Array_0_i32 a={.data=x,.len=2}; fn_count(&a)"
        for filtered in (False, True):
            for src, reason in [
                (pair(filtered).replace("buf[j] >= 0", "4 / (buf[j] - 1) >= 0"), b"zero divisor"),
                (pair(filtered).replace("hits: usize = 0", "hits: usize = 18446744073709551615"), b"overflow"),
            ]:
                for cap in (1, 2):
                    prefix = f"#define NOVA_CAP {cap}\n"
                    expected = trapped(prefix + Compiler(src).build(True), call)
                    self.assertEqual(expected[0], -6)
                    self.assertIn(b"stack capacity" if cap == 1 else reason, expected[1])
                    for stream in (False, True):
                        code, sites = generate(src, stream=stream)
                        self.assertEqual(bool(sites), reason == b"zero divisor")
                        self.assertEqual(trapped(prefix + code, call), expected)

    def test_other_hits(self):
        # The remaining hits in the frozen corpus, including the two copies.
        for path, body in [
            ("bench01/work.nova", """
                for(size_t n=0;n<128;n++){
                    size_t s=0;
                    for(size_t i=0;i<n;i++) if((i+247)%251%2==0) s+=(i+247)%251;
                    if(fn_compact(n,247)!=s) abort();
                }"""),
            ("examples/v01/compact.nova", "if(fn_main()!=0) abort();"),
            ("versus_c/chains/work.nova", """
                int32_t x[]={-1,0,1};
                Array_0_i32 a={.data=x,.len=3};
                if(fn_count(&a)!=2) abort();"""),
            ("versus_c/scan/work.nova", """
                int32_t x[]={-1,0,1}, y[]={7,7,7};
                Array_0_i32 a={.data=x,.len=3}, b={.data=y,.len=3};
                if(fn_keep(&a,&b)!=2 || y[0]!=0 || y[1]!=1 || y[2]!=7) abort();"""),
        ]:
            src = (LOOPS.parents[1] / path).read_text()
            for code in (Compiler(src).build(True), p1(src)[0], generate(src)[0],
                         generate(src, stream=True)[0]):
                execute(code, "int main(void) {" + body + "return 0;}")
