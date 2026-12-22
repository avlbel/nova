"""Cross the vector loops with short exact allocations, capacity and trap tests."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tally_check as checks
import tally_vector as vec
from select_check import baseline

EXACT = r"""
#include <assert.h>
#include <string.h>
int main(void) {
    size_t runs = 0;
    for (size_t n=0; n<=16; ++n) {
        for (size_t pad=0;pad<2;++pad) {
            S_Item *base=malloc((n+pad)*sizeof(*base));
            assert(!n || base);
            S_Item *p = pad ? base+1 : base;
            S_Item orig[16];
            NStack st={p,n,1,n};
            Array_0_Item a={{&st,0,1},n,p};
            for (size_t mask=0;mask<((size_t)1<<n);++mask) {
                size_t want=0;
                for(size_t j=0;j<n;++j) {
                    int32_t x=(mask>>j)&1 ? INT32_MIN : INT32_MAX;
                    orig[j]=p[j]=(S_Item){x,(int32_t)j};
                    if(j && p[j-1].f_id!=x) ++want;
                }
                assert(fn_work(&a)==want);
                assert(a.len==n && a.data==p && a.frame.stack==&st);
                assert(st.top==n && st.depth==1 && st.capacity==n && st.data==p);
                assert(!n || !memcmp(p,orig,n*sizeof(*p)));
                assert(!lanes_Array_0_Item[0].top && !lanes_Array_0_Item[0].depth);
                ++runs;
            }
            free(base);
        }
    }
    assert(runs==262142);
}
"""


def emit(text, variant):
    code, trace = vec.emit(text, variant)
    return code, trace["work"]["selection"].get("count_site")


def layouts(variants):
    wide = checks.BASE.replace("stock: i32", "stock: i32\n    stamp: i32")
    code, trace = vec.emit(wide, "sse2")
    assert trace["work"]["selection"] == {"reason": "two signed fields"}
    assert code == baseline(wide)
    for variant in variants:
        for rename in (False, True):
            text = checks.BASE
            if rename:
                text = (
                    text.replace("stock", "alt")
                    .replace("events", "log")
                    .replace("total", "hits")
                )
            before, _ = checks.generate(text, "guardless")
            after, site = emit(text, variant)

            def fallback(code):
                return code.split("nova_select_n", 1)[1].split("} else {", 1)[1]

            assert site and fallback(before) == fallback(after)


def exact(tmp, sanitize, variants, source=checks.BASE, driver=EXACT):
    for variant in variants:
        code, site = emit(source, variant)
        assert site
        if variant in vec.PLAIN:
            assert "#pragma omp" not in code
        else:
            assert ("_mm_cmp" if variant == "sse2" else "#pragma omp") in code
        (tmp / "exact.c").write_text(code + driver)
        for cc in ("gcc", "clang"):
            args = vec.flags(variant)
            if sanitize:
                args += [*checks.SAN, "-no-pie"]
                if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                    args += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
            checks.command(
                tmp,
                cc,
                "-std=c11",
                "-O2",
                *args,
                "-DNOVA_CAP=16",
                "exact.c",
                "-o",
                "run",
            )
            checks.command(tmp, "./run")
            print(cc, variant, "262142 exact", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--pointer", action="store_true")
    args = p.parse_args()
    variants = ("pointer",) if args.pointer else vec.VARIANTS
    layouts(variants)
    with TemporaryDirectory() as work:
        tmp = Path(work)
        exact(tmp, args.sanitize, variants)
        checks.verify(tmp, emit, variants, args.sanitize, vec.flags)
