"""Diagnostic C only. Count visits of the backward prefix scan, including skipped pairs."""
from argparse import ArgumentParser
from itertools import product
import os
from pathlib import Path
import signal
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory

import open_time as trial
from open_time import grid, rt, control


def replace(text, old, new):
    assert text.count(old) == 1
    return text.replace(old, new)


def instrument(code):
    code = "#include <stddef.h>\nstatic size_t nv_visits;\nextern size_t nv_expected;\n" + code
    i = "const size_t nv_i=--nv_back;"
    code = replace(code, i, i+"\n++nv_visits;")
    f = "S_Stats v = fn_work(&a);"
    return replace(code, f, "nv_visits=0;\n"+f+"\nif (nv_visits != nv_expected) abort();")


def driver():
    main = "int main(void) {"
    return replace(trial.grid_time.DRIVER.read_text(), main,
                   "size_t nv_expected;\n"+main+"\n"
                   "    if (fread(&nv_expected, sizeof nv_expected, 1, stdin) != 1) return 2;")


def check(tmp, packets, san):
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    (tmp/"driver.c").write_text(driver())
    good = bad = 0
    for cc, task in product(rt.CC, rt.TASKS):
        flags = [cc, *rt.flags(cc, san)]
        unit, _ = trial.generate(trial.PROGRAMS[task], trial.SUBJECT)
        (tmp/"work.c").write_text(instrument(unit))
        for kind in ("driver", "work"):
            args = [f"-DWIDTH={len(rt.native.FIELDS[task])}"] if kind == "driver" else []
            sp.run([*flags, *args, "-c", kind+".c", "-o", kind+".o"], cwd=tmp,
                   check=True, timeout=60)
        if san:
            control.instrumented(tmp/"work.o", "fn_work")
            control.instrumented(tmp/"driver.o", "main")
        sp.run([*flags, "driver.o", "work.o", *(["-no-pie"] if san else []), "-o", "app"],
               cwd=tmp, check=True, timeout=60)
        for seed, samples in packets.items():
            for label in grid.ORDERS:
                raw, desc = samples[task,label]
                data = raw[:8] + bytes(8) + raw[16:]
                for wrong in (False, True):
                    want = desc["readbacks"] + int(wrong)
                    p = sp.run([tmp/"app"], input=pack("<Q",want)+data, capture_output=True, timeout=30)
                    expected = (-signal.SIGABRT, b"", b"") if wrong else (0, bytes(16), b"")
                    assert (p.returncode, p.stdout, p.stderr) == expected, (
                        cc, task, label, seed, wrong, p.returncode, p.stderr[:200])
                    good += not wrong
                    bad += wrong
    print("diagnostic", "ASan/UBSan" if san else "release", good, "matches", bad, "detected")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        check(Path(work), {s: grid.inputs(s) for s in trial.SEEDS}, args.sanitize)
