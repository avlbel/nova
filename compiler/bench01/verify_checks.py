"""Differential checks of the guarded benchmark specialization."""
import subprocess as sp
import tempfile
from pathlib import Path

from checks import FLAGS, TASKS, build

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    build(d)
    source = d / "E.c"
    with source.open("a") as f:
        f.write("""
#include <assert.h>
int main(int argc, char **argv) {
    if (argc > 1) return fn_scan(2, SIZE_MAX);
""")
        for task in TASKS:
            limit = 300000 if task == "pool" else 800000
            f.write(f"""
    {{
        size_t sizes[] = {{0, 1, 2, 255, 256, 257, {limit}, {limit + 1}}};
        size_t seeds[] = {{0, 1000000, 1000001}};
        for (size_t i = 0; i < 8; ++i)
            for (size_t j = 0; j < 3; ++j) {{
                size_t a = fn_{task}(sizes[i], seeds[j]);
                size_t b = slow_{task}(sizes[i], seeds[j]);
                assert(a == b);
            }}
    }}
""")
        f.write("return 0;\n}\n")
    sp.run(FLAGS + [source, "-o", d / "verify"], check=True)
    sp.run([d / "verify"], check=True)
    trap = sp.run([d / "verify", "overflow"], cwd=d, capture_output=True)
    if not trap.returncode or b"Nova trap: overflow" not in trap.stderr:
        raise RuntimeError(trap)
