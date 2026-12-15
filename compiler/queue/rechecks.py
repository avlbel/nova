"""Offline ablation for four audited queue kernels ONLY. Never used by nova01."""
import csv
import ctypes
import hashlib
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from stores import DRIVER, HERE, build, inputs, model

# Pin the entire generated translation unit, including runtime and call sites.
AUDIT = {
    "bind1": "c52f1d21ad49297f0332858e2d98379ad01392ad8170fca46ea527eeba1d3644",
    "bind2": "2f19c38e104f1137fcd563ddb0a6feaa68985dd0c35e2244c0fad31a6fb2eabf",
    "read1": "6ee593fcd418f67d7c26d24fb010084cb70b3fedd956ea0173c6be3dd27da3bf",
    "read2": "52989f5ac7e862ee5687ce51e247992122f68d81b434b150b47dcb047fe16a74",
}
MODES = ["base", "access", "delete", "both"]
CC = ["cc", "-std=c11", "-O3", "-march=native"]


def variant(name, code, mode):
    if hashlib.sha256(code.encode()).hexdigest() != AUDIT[name]:
        raise ValueError(f"{name} changed, review proofs before repeating")
    if mode in ("access", "both"):
        code = "".join(line for line in code.splitlines(True)
                       if "invalid entity handle" not in line)
    if mode in ("delete", "both"):
        code = code.replace("    if (!has_Store_0_Job(s, h)) return false;", "")
    return code


def check(code, exe, cases):
    lib = exe.with_suffix(".so")
    sp.run(CC + ["-shared", "-fPIC", "-x", "c", "-", "-o", lib],
           input=code, text=True, check=True)
    f = ctypes.CDLL(str(lib)).fn_run
    f.argtypes = [ctypes.c_size_t] * 3
    f.restype = ctypes.c_size_t
    for args, expected in cases:
        if f(*args) != expected:
            raise ValueError((exe, args))
    sp.run(CC + ["-x", "c", "-", "-o", exe], input=code + DRIVER,
           text=True, check=True)
    diagnostic = b"invalid entity handle" in exe.read_bytes()
    size = sp.check_output(["nm", "-S", exe], text=True)
    length = next(int(s.split()[1], 16) for s in size.splitlines()
                  if s.endswith(" fn_run"))
    print(exe.name, length, "diagnostic", diagnostic, file=sys.stderr)


def run(d):
    cases = [(a, model(*a)) for a in inputs()]
    cases.append(((5000000, 1741, 7), 339602863))
    apps = {}
    for name in AUDIT:
        i = name[-1]
        src = HERE / "entity" / (f"access/bind{i}.nova" if name.startswith("bind")
                                 else f"trial{i}/queue.nova")
        build(src, d, compact=False)
        original = (d / "q.c").read_text()
        for mode in MODES:
            exe = d / f"{name}-{mode}"
            check(variant(name, original, mode), exe, cases)
            apps[name, mode] = exe
    rng = random.Random(4201)
    rows = csv.writer(sys.stdout, lineterminator="\n")
    rows.writerow("width round kernel mode ns hash".split())
    for width in (32, 4096):
        ratios = {key: [] for key in apps}
        for r in range(32):
            hashes = set()
            for name in rng.sample(list(AUDIT), len(AUDIT)):
                elapsed = {}
                for mode in rng.sample(MODES, len(MODES)):
                    ns, h = map(int, sp.check_output(
                        [apps[name, mode], str(width), str(617 + r)]).split())
                    hashes.add(h)
                    elapsed[mode] = ns
                    rows.writerow([width, r, name, mode, ns, h])
                for mode in MODES:
                    ratios[name, mode].append(elapsed[mode] / elapsed["base"])
            if len(hashes) != 1:
                raise ValueError((width, r))
        for name in AUDIT:
            print(width, name, [round(100 * (statistics.median(ratios[name, m]) - 1), 2)
                                for m in MODES[1:]], file=sys.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
