"""Instrument the C11 reference for both empty subview operations."""

from pathlib import Path
import tempfile

import arithmetic_check as probe
from compiler01 import Compiler

MAIN = """
#include <assert.h>
int main(void){
    NString zero = fn_cut((NString){NULL,0},0);
    assert(!zero.data && !zero.len);
    const uint8_t bytes[]={65,208,175};
    NString empty=fn_cut((NString){bytes,0},0);
    assert(empty.data==bytes && !empty.len);
    NString end=fn_cut((NString){bytes,3},END);
    assert(end.data==bytes+3 && !end.len);
}
"""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        failures = 0
        for cc in ("clang", "gcc"):
            for method, n in (("slice_bytes", 3), ("slice", 2)):
                src = f"fn cut(s:String,i:usize)->String{{return s.{method}(i,i)}}"
                code = Compiler(src).build(library=True) + MAIN.replace("END", str(n))
                unit = probe.build(Path(work), cc, code, True)
                got = probe.observe(unit, [])
                if got != (0, b"", b""):
                    failures += 1
                print(cc, method, got[0], got[2].splitlines()[:1], flush=True)
        if failures:
            raise SystemExit(1)
