"""Reproduce the fixed-source entity access experiment from this directory."""
import csv
import ctypes
import hashlib
import random
import statistics
import subprocess as sp
import tempfile
from time import perf_counter_ns

import tiktoken

from access import emit, Path
from experiment import inputs
from oracle import model

MODES = ("plain", "old", "inline", "allinline", "twice", "once", "fields", "opt")


def run(d):
    cases = [(x, model(*x)) for x in inputs()]
    enc = tiktoken.get_encoding("o200k_base")
    libs = {}
    with open("validation.csv", "w") as out:
        rows = csv.writer(out, lineterminator="\n")
        rows.writerow("link mode trial tokens cases stress object_sha256".split())
        for link in ("shared", "local"):
            for t in (1, 2):
                paths = {"plain": f"../../solutions/nova{t}/queue.nova",
                         "old": f"../trial{t}/queue.nova", "opt": f"optional{t}.nova"}
                for mode in MODES:
                    c = emit(t, mode)
                    key = (link, mode, t)
                    so = d / f"{link}_{mode}_{t}.so"
                    obj = d/"out.o"
                    extra = ["-fno-semantic-interposition"] if link == "local" else []
                    sp.run(["cc", "-std=c11", "-O3", "-march=native", "-fPIC",
                            *extra, "-x", "c", "-c", "-", "-o", obj],
                           input=c, text=True, check=True)
                    sp.run(["cc", "-shared", obj, "-o", so], check=True)
                    f = ctypes.CDLL(str(so)).fn_run
                    f.restype = ctypes.c_size_t
                    f.argtypes = [ctypes.c_size_t]*3
                    libs[key] = f
                    for args, expected in cases:
                        if f(*args) != expected:
                            raise ValueError((key, args))
                    digest = f(5000000, 1741, 7)
                    if digest != 339602863:
                        raise ValueError((key, digest))
                    if mode in ("inline", "allinline"):
                        paths[mode] = paths["old"]
                    path = Path(paths.get(mode, f"bind{t}.nova"))
                    rows.writerow([*key, len(enc.encode(path.read_text())), len(cases),
                                   digest, hashlib.sha256(obj.read_bytes()).hexdigest()])
                    out.flush()
    rng = random.Random(145)
    with open("timing.csv", "w") as out:
        rows = csv.writer(out, lineterminator="\n")
        rows.writerow("link mode trial width round ns hash".split())
        for width in (32, 4096):
            times = {key: [] for key in libs}
            for r in range(15):
                results = set()
                for key in rng.sample(list(libs), len(libs)):
                    t0 = perf_counter_ns()
                    val = libs[key](500000, 617+r, width)
                    ns = perf_counter_ns() - t0
                    times[key].append(ns/1e6)
                    results.add(val)
                    rows.writerow([*key, width, r, ns, val])
                if len(results) != 1:
                    raise ValueError((width, r))
                out.flush()
            for key, series in times.items():
                print(width, *key, round(statistics.median(series), 3), flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
