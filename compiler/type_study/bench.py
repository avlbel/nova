"""Generate all four builds, verify each and time distinct C sources once."""
import csv
import ctypes
import hashlib
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from prototype import MODES, ROOT, compile_study, source

sys.path.insert(0, str(ROOT / "generalization"))
from run import cases, CC, DRIVER, TYPES


def external(text):
    return text.replace("width: usize)", "width: usize, initial: usize)").replace(
        "energy: 7 }", "energy: initial }")


def kernel(kind, mode):
    text = source("world" if kind == "input" else kind, mode)
    if kind == "input":
        text = external(text)
    code, sizes, guards = compile_study(text, mode)
    if kind == "input":
        code = code.replace(" fn_run(", " fn_input(") + """
static volatile size_t initial_energy = 7;
size_t fn_run(size_t n, size_t seed, size_t width) {
    return fn_input(n, seed, width, initial_energy);
}
"""
    return code, sizes, guards


def run(d):
    refs = {k: cases(k) for k in ("world", "cache")}
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("kind round seed modes ns hash cell resident".split())
    rng = random.Random(1903)
    for kind in ("world", "cache", "input"):
        task = "world" if kind == "input" else kind
        store = "Local_Store_0_" + TYPES[task]
        builds = {}
        for mode in MODES:
            code, sizes, guards = kernel(kind, mode)
            lib = d / f"{kind}-{mode}.so"
            sp.run(CC + ["-shared", "-fPIC", "-x", "c", "-", "-o", lib],
                   input=code, text=True, check=True)
            fn = ctypes.CDLL(str(lib)).fn_run
            fn.argtypes = [ctypes.c_size_t] * 3
            fn.restype = ctypes.c_size_t
            for args, expected in refs[task]:
                if fn(*args) != expected:
                    raise ValueError((kind, mode, args))
            builds.setdefault(code, []).append(mode)
            print(kind, mode, sorted(sizes.items()), guards,
                  hashlib.sha256(code.encode()).hexdigest()[:12], file=sys.stderr, flush=True)
        apps = {}
        for code, modes in builds.items():
            label = "+".join(modes)
            exe = d / (kind + label)
            sp.run(CC + ["-x", "c", "-", "-o", exe], text=True, check=True,
                   input=code + DRIVER.replace("STORENAME", store).replace("EVENTS", "2000000"))
            apps[label] = exe
        times = {key: [] for key in apps}
        for r in range(21):
            results = set()
            for m in rng.sample(list(apps), len(apps)):
                ns, h, cell, resident = map(int, sp.check_output(
                    [apps[m], "16384", str(9123+r)]).split())
                times[m].append(ns)
                results.add(h)
                out.writerow([kind, r, 9123+r, m, ns, h, cell, resident])
            if len(results) != 1:
                raise ValueError((kind, r))
        for m, ns in times.items():
            ratios = [v / b for v, b in zip(ns, times["usize"])]
            print(kind, m, round(statistics.median(ns)/1e6, 3),
                  round(100*(statistics.median(ratios)-1), 2),
                  sum(x < 1 for x in ratios), file=sys.stderr, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
