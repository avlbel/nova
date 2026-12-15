"""Linux x86-64, CPython 3.9+, GCC. Run pinned to one logical CPU."""
import csv
import ctypes
import json
from pathlib import Path
import random
import runpy
import statistics
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CC = ["cc", "-std=c11", "-O3", "-march=native", "-I", str(HERE)]
ENTITIES = dict(queue="Job", tree="Branch", world="Actor", cache="Entry")
MODES = ("c", "matched", "nova")
queue_model = runpy.run_path(str(ROOT / "queue/oracle.py"))["model"]
other_model = runpy.run_path(str(ROOT / "generalization/oracle.py"))["model"]


def cases(kind):
    rng = random.Random(702)
    args = [(n, s, w) for n in range(65) for w in (1, 2, 3, 8, 31)
            for s in (0, 7, 191, 2147483646)]
    args += [(rng.randrange(5000), rng.randrange(2147483647),
              rng.choice([1, 2, 7, 33, 255, 4096])) for _ in range(400)]
    args.append((5000000, 1741, 7))
    return [(a, queue_model(*a) if kind == "queue" else other_model(kind, *a))
            for a in args]


def instrument(code, kind, layout):
    name = layout + "_Store_0_" + ENTITIES[kind]
    code += f"""
#define CELL_BYTES sizeof(Slot_{name})
#define ROW_PAGES pages(lanes_{name}[0].data, lanes_{name}[0].capacity * CELL_BYTES)
"""
    if kind == "queue":
        marks = f"lanes_{layout}_Array_ref_0_Job[0]"
        link = "NLocalLink" if layout == "Local" else "NIndex"
        code += f"""
#define QUEUE
#define MARK_PAGES pages({marks}.data, {marks}.capacity * sizeof({link}))
"""
    return code


def source(kind, mode):
    if mode == "nova":
        src = (ROOT / "queue/entity/access/bind1.nova" if kind == "queue"
               else ROOT / "generalization" / (kind + ".nova"))
        cmd = [sys.executable, ROOT / "nova01.py", "--library", "--opt-ranges", src]
        layout = json.loads(sp.check_output(cmd + ["--inspect"]))["run"]["compact_store"]["layout"]
        code = sp.check_output(cmd + ["--emit-c"], text=True)
        return instrument(code, kind, layout)
    else:
        code = "#define MATCHED\n" if mode == "matched" else ""
        code += f"""
#include "{kind}.c"
#define CELL_BYTES sizeof(Row)
#define ROW_PAGES pages(rows.data, rows.bytes)
#define MARK_PAGES pages(marks.data, marks.bytes)
"""
    return code + ("\n#define QUEUE\n" if kind == "queue" else "")


def prepare(d):
    apps = {}
    for kind in ENTITIES:
        refs = cases(kind)
        for mode in MODES:
            exe = d / f"{kind}-{mode}"
            code = source(kind, mode)
            lib = exe.with_suffix(".so")
            sp.run(CC + ["-shared", "-fPIC", "-x", "c", "-", "-o", lib],
                   input=code, text=True, check=True)
            fn = ctypes.CDLL(str(lib)).fn_run
            fn.argtypes = [ctypes.c_size_t] * 3
            fn.restype = ctypes.c_size_t
            for args, expected in refs:
                if fn(*args) != expected:
                    raise ValueError((kind, mode, args, expected))
            sp.run(CC + ["-x", "c", "-", "-o", exe],
                   input=code + '\n#include "driver.h"\n', text=True, check=True)
            apps[kind, mode] = exe
            print(kind, mode, "passed", file=sys.stderr, flush=True)
    return apps


def run(d):
    apps = prepare(d)
    rng = random.Random(21236)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("kind width events round seed mode ns hash cell resident".split())
    for width, n in [(32, 500000), (4096, 500000), (16384, 2000000)]:
        times = {}
        for r in range(21):
            seed = 9123 + r
            for kind in rng.sample(list(ENTITIES), len(ENTITIES)):
                results = set()
                for mode in rng.sample(MODES, len(MODES)):
                    ns, h, warm, cell, mem = map(int, sp.check_output(
                        [apps[kind, mode], str(n), str(seed), str(width)]).split())
                    times[kind, mode, r] = ns
                    results.add((warm, h))
                    out.writerow([kind, width, n, r, seed, mode, ns, h, cell, mem])
                if len(results) != 1:
                    raise ValueError((kind, width, r))
        sys.stdout.flush()
        for kind in ENTITIES:
            for mode in MODES:
                ns = [times[kind, mode, r] for r in range(21)]
                ratios = [times[kind, "nova", r] / v for r, v in enumerate(ns)]
                print(width, kind, mode, round(statistics.median(ns)/1e6, 3),
                      round(100*(statistics.median(ratios)-1), 2),
                      sum(x > 1 for x in ratios), file=sys.stderr, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
