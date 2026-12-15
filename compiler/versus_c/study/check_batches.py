"""Sanitized comparison with the checked implementation and fallback limits."""

from bench import Path, sp, tempfile
from scratch import Compiler, source
import os

PROBE = """
#include <assert.h>
int main(void) {
    size_t seeds[] = {0, 7, 16777216, 16777217};
    for (size_t w=0; w<=128; ++w)
        for (size_t n=0; n<=32; ++n)
            for(size_t j=0;j<4;j++)
                assert(fn_run(n,seeds[j],w)==slow_run(n,seeds[j],w));
    assert(fn_run(200000,9123,1)==slow_run(200000,9123,1));
    assert(fn_run(6000,9123,128)==slow_run(6000,9123,128));
    // 8*(128+3) is the largest reservation. The frame must be released.
    for(size_t j=0;j<2;j++)
        assert(!lanes_Array_0_usize[j].depth && !lanes_Array_0_usize[j].top);
}
"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "verify"
        for reuse in (False, True):
            code = Compiler(source("nova", reuse), opt_ranges=True).build(True)
            for flags in ([], ["-DNOVA_STATIC_STACKS"]):
                sp.run(
                    [
                        "cc",
                        "-O2",
                        "-fsanitize=address,undefined",
                        "-fno-sanitize-recover=all",
                        "-no-pie",
                        "-DNOVA_CAP=1048",
                        *flags,
                        "-x",
                        "c",
                        "-",
                        "-o",
                        exe,
                    ],
                    input=code + PROBE,
                    text=True,
                    check=True,
                )
                sp.run(
                    [exe],
                    env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
                    check=True,
                )
                print("passed", reuse, flags, flush=True)
