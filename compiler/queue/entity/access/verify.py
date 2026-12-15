"""Verify optional lookup on stale links and exercise all access variants."""
import os
import subprocess as sp
import tempfile
from pathlib import Path
from access import emit

driver = """
#include <assert.h>
int main(void) {
    assert(fn_run(5000000,1741,7) == 339602863);
    assert(fn_run(8,73,3) == 329959583);
    assert(fn_run(100,12,2) == 55658890);
    OPTIONAL_TEST
    return 0;
}
"""
optional = """
    Pool_0_Job p = open_Pool_0_Job(NULL,"probe");
    assert(fn_zzOpt((NLink){0}, &p) == 0);
    NLink h = insert_Pool_0_Job(&p, (S_Job){.f_id=71}, "first");
    assert(fn_zzOpt(h, &p) == 71);
    assert(remove_Pool_0_Job(&p,h));
    NLink replacement = insert_Pool_0_Job(&p, (S_Job){.f_id=99}, "reuse");
    assert(h.slot == replacement.slot);
    assert(fn_zzOpt(h, &p) == 0);
    assert(fn_zzOpt(replacement, &p) == 99);
    leave_frame(&p.frame);
"""
with tempfile.TemporaryDirectory() as d:
    exe = Path(d)/"q"
    for t in (1, 2):
        for mode in ("inline", "allinline", "twice", "once", "fields", "opt"):
            c = emit(t, mode) + driver.replace("OPTIONAL_TEST", optional if mode == "opt" else "")
            sp.run(["cc", "-std=c11", "-O1", "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all", "-no-pie", "-DNOVA_CAP=8",
                    "-x", "c", "-", "-o", exe], input=c, text=True, check=True)
            sp.run([exe], check=True, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
            print(t, mode, "PASS", flush=True)
