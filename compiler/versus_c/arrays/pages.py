"""Count resident pages containing the twenty outputs, outside timing (Linux)."""

import subprocess as sp
import tempfile
from pathlib import Path

from run import Compiler, nova

PROBE = r"""
#include <unistd.h>
#include <assert.h>
static uintptr_t pages[128];
static size_t count;
static void capture(int32_t *p, size_t n) {
    const uintptr_t width = sysconf(_SC_PAGESIZE);
    for (uintptr_t a = (uintptr_t)p / width * width; a < (uintptr_t)(p+n); a += width) {
        size_t j = 0;
        while (j < count && pages[j] != a) ++j;
        if (j == count) {
            unsigned char state = 0;
            assert(count < 128 && mincore((void *)a, width, &state) == 0 && (state & 1));
            pages[count++] = a;
        }
    }
}
"""

MAIN = r"""
int main(void) {
    Array_0_i32 xs = open_Array_0_i32(NULL,"host");
    resize_frame(xs.frame, 1024, "host");
    for (int i=0; i<1024; ++i) xs.data[i]=i%31;
    size_t sizes[]={128,129,1024,128};
    for(size_t j=0;j<4;++j) {
        xs.len=sizes[j];
        int32_t result=fn_kernel(&xs);
        int32_t expected=0;
        for(size_t i=0;i<xs.len;i++) expected+=20*xs.data[i]+210;
        assert(result==expected);
        printf("%zu %zu %zu\n",xs.len,count,count*sysconf(_SC_PAGESIZE)/1024);
    }
}
"""


def measure(app, mode):
    c = Compiler(nova("twenty"), opt_ranges=True, static_lanes=True, array_layout=mode)
    code = c.build().replace("int main(void){return fn_main();}", MAIN)
    marker = "size_t v_i="
    assert code.count(marker) == (1 if mode in (None, "offset") else 2)
    capture = "".join(f"capture(v_a{i}.data, v_a{i}.len);\n" for i in range(20))
    code = code.replace(marker, capture + marker)
    sp.run(
        ["cc", "-O3", "-march=native", "-x", "c", "-", "-o", app],
        text=True,
        input="#define _DEFAULT_SOURCE\n#include <sys/mman.h>\n#include <stdint.h>\n"
        + PROBE
        + code,
        check=True,
    )
    return sp.check_output([app], text=True)


if __name__ == "__main__":
    print("mode n cumulative_pages KiB")
    with tempfile.TemporaryDirectory() as d:
        for mode in (None, "offset", "hoist", "auto", "reserve"):
            for line in measure(Path(d) / "pages", mode).splitlines():
                print(mode or "planned", line)
