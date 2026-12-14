"""Additional lifetime and overflow checks for the fixed set of submissions."""
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from oracle import model

# Both submitted C solutions allocate exclusively with calloc and free.
DRIVER = """
#include <assert.h>
#include <stdlib.h>
static int count;
void *__real_calloc(size_t, size_t);
void __real_free(void *);
void *__wrap_calloc(size_t n, size_t width) {
    void *p = __real_calloc(n, width);
    if (p) ++count;
    return p;
}
void __wrap_free(void *p) {
    if (p) --count;
    __real_free(p);
}
extern size_t ENTRY(size_t, size_t, size_t);
int main(void) {
    for (size_t i = 0; i < 50; ++i) {
        ENTRY(12000, i, 4096);
        assert(!count);
    }
    assert(ENTRY(5000000, 1741, 7) == 339602863);
    assert(!count);
}
"""


def audit(src, d):
    exe = d / "test"
    if src.suffix == ".rs":
        main = d / "main.rs"
        main.write_text(src.read_text() + """
fn main() {
    for i in 0..50 { run(12000, i, 4096); }
    assert_eq!(run(5000000, 1741, 7), 339602863);
}
""")
        sp.run(["rustc", "--edition=2021", "-C", "overflow-checks=yes",
                "-C", "debug-assertions=yes", "-O", main, "-o", exe], check=True)
    else:
        nova = src.suffix == ".nova"
        if nova:
            sp.run([sys.executable, "../nova01.py", "--library", "--emit-c",
                    "--opt-ranges", src, "-o", d/"generated.c"], check=True)
            src = d/"generated.c"
        driver = d/"driver.c"
        driver.write_text(DRIVER.replace("ENTRY", "fn_run" if nova else "run"))
        sp.run(["cc", "-std=c11", "-O1", "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all", "-no-pie", "-Wl,--wrap=calloc,--wrap=free",
                src, driver, "-o", exe], check=True)
    sp.run([exe], check=True, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))


if __name__ == "__main__":
    if model(5000000, 1741, 7) != 339602863:
        raise ValueError("stress reference changed")
    for path in sorted(Path("solutions").glob("*/*")) + [Path("control/queue.nova")]:
        with tempfile.TemporaryDirectory() as tmp:
            audit(path, Path(tmp))
        print(path, "PASS", flush=True)
