"""Ablate two proofs on the same Nova tree, alongside plain C."""
import csv
import ctypes
from dataclasses import replace
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from compare import CC, ROOT, cases, instrument, source

sys.path.insert(0, str(ROOT))
from compact01 import plan_store
from nova01 import Compiler

MODES = ("Local", "Index", "Dense", "c")


def kernel(mode):
    if mode == "c":
        return source("tree", "c")
    if mode == "Dense":
        code = source("tree", "nova")
        if "Slot_Dense_Store_0_Branch" not in code:
            raise ValueError("tree lost dense specialization")
        return code

    def restrict(*args):
        plan = plan_store(*args)
        if plan is None or plan.layout != "Dense":
            raise ValueError("can only weaken a proven layout")
        return replace(plan, layout=mode)

    with patch("compiler01.plan_store", restrict):
        c = Compiler((ROOT / "generalization/tree.nova").read_text(), opt_ranges=True)
        return instrument(c.build(True), "tree", mode)


def run(d):
    refs = cases("tree")
    for mode in MODES:
        code = kernel(mode)
        lib = d / (mode + ".so")
        sp.run(CC + ["-shared", "-fPIC", "-x", "c", "-", "-o", lib],
               input=code, text=True, check=True)
        fn = ctypes.CDLL(str(lib)).fn_run
        fn.argtypes = [ctypes.c_size_t] * 3
        fn.restype = ctypes.c_size_t
        for args, expected in refs:
            if fn(*args) != expected:
                raise ValueError((mode, args))
        sp.run(CC + ["-x", "c", "-", "-o", d / mode],
               input=code + '\n#include "driver.h"\n', text=True, check=True)
        print(mode, "passed", file=sys.stderr, flush=True)
    rng = random.Random(9182)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("width events round seed mode ns hash cell resident".split())
    for width, n in [(32, 500000), (4096, 500000), (16384, 2000000)]:
        times = {}
        for r in range(21):
            seed = 9123 + r
            results = set()
            for mode in rng.sample(MODES, len(MODES)):
                ns, h, warm, cell, mem = map(int, sp.check_output(
                    [d / mode, str(n), str(seed), str(width)]).split())
                times[mode, r] = ns
                results.add((warm, h))
                out.writerow([width, n, r, seed, mode, ns, h, cell, mem])
            if len(results) != 1:
                raise ValueError((width, r))
        sys.stdout.flush()
        for mode in MODES:
            ns = [times[mode, r] for r in range(21)]
            ratios = [times["Dense", r] / v for r, v in enumerate(ns)]
            print(width, mode, round(statistics.median(ns)/1e6, 3),
                  round(100*(statistics.median(ratios)-1), 2),
                  sum(x < 1 for x in ratios), file=sys.stderr, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
