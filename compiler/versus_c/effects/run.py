"""EAN-13 field demand and full-result control. Linux x86-64."""

import csv
import json
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from effects01 import optimize
from nova01 import Compiler

MODES = ("base", "effects", "guards", "combined", "manual", "c", "cpp", "rust", "goose")
ROUNDS = 21
N = 500000


def oracle(payload):
    digits = f"{payload:012d}"
    total = sum(int(c) * w for c, w in zip(digits, (1, 3) * 6))
    return int(digits[:3]), -total % 10


def dataset(d, flags=False):
    if flags:
        rng = random.Random(5703)
        xs = [0, 1, 2**64 - 1] + [rng.getrandbits(64) for _ in range(N - 3)]
        low = sum(v % 256 for v in xs)
        both = low + sum(v.bit_count() for v in xs)
        print("sums", low, both, flush=True)
        (d / "data").write_bytes(struct.pack(f"<{N + 3}Q", N, low, both, *xs))
        return
    assert oracle(400638133393) == (400, 1)
    rng = random.Random(5701)
    xs = [0, 1, 999999999999, 400638133393]
    xs.extend(rng.randrange(10**12) for _ in range(N - len(xs)))
    prefix = both = 0
    for x in xs:
        p, digit = oracle(x)
        prefix += p
        both += p + digit
    print("sums", prefix, both, flush=True)
    (d / "data").write_bytes(struct.pack(f"<{N + 3}Q", N, prefix, both, *xs))


def build(d, flags=False):
    srcdir = HERE / "flags" if flags else HERE

    def call(*args):
        sp.run(args, cwd=HERE, check=True)

    def app(name, *args):
        call("cc", "-O3", "-march=native", "-I", d, "driver.c", *args, "-o", d / name)

    src = (srcdir / "work.nova").read_text()
    field, expr, removed, helper = (
        ("low", "xs[i] % 256", ["active", "let n"], "count")
        if flags
        else ("prefix", "xs[i] / 1000000000 % 1000", ["digit", "let check"], "checksum")
    )
    manual = src.replace(
        "let product = describe(xs[i])\n        sum = sum + product." + field,
        "sum = sum + " + expr,
        1,
    )
    assert manual != src
    fast, trace = optimize(src)
    a, b = trace["sites"]
    assert a["skipped"] == removed and b["target"] == "describe"
    assert f"fn_{helper}(" not in fast.done[a["target"]]
    assert f"fn_{helper}(" in fast.done["describe"]
    guards, checked = optimize(src, budget=0, prove_arithmetic=True)
    combined, _ = optimize(src, prove_arithmetic=True)
    assert checked["certified_arithmetic"] == [helper]
    assert set(guards.fns) == set(Compiler(src).fns)
    assert '"overflow"' in fast.done[helper] and '"overflow"' not in guards.done[helper]
    trace["guard_only"] = checked["certified_arithmetic"]
    (d / "trace.json").write_text(json.dumps(trace, indent=2) + "\n")
    sizes = {}
    for name, c in [
        ("base", Compiler(src)),
        ("manual", Compiler(manual)),
        ("effects", fast),
        ("guards", guards),
        ("combined", combined),
    ]:
        (d / "generated.h").write_text(c.build(library=True))
        app(name, "bridge.c")
        sizes[name] = int(
            sp.check_output(["size", d / name], text=True).splitlines()[1].split()[0]
        )
    (d / "sizes.json").write_text(json.dumps(sizes, indent=2) + "\n")
    app("c", srcdir / "work.c")
    call(
        "g++",
        "-x",
        "c++",
        "-std=c++17",
        "-O3",
        "-march=native",
        "-c",
        srcdir / "work.c",
        "-o",
        d / "cpp.o",
    )
    app("cpp", d / "cpp.o", "-lstdc++")
    call(
        "rustc",
        "--edition=2021",
        "-Copt-level=3",
        "-Ctarget-cpu=native",
        "--crate-type=staticlib",
        srcdir / "work.rs",
        "-o",
        d / "rust.a",
    )
    app("rust", d / "rust.a", "-lm", "-ldl", "-lpthread")
    call(
        "goose",
        "--standalone",
        "--header",
        d / "go.h",
        "-o",
        d / "go.c",
        srcdir / "work.goose",
    )
    app("goose", "-DGOOSE", "bridge.c", d / "go.c", "-lm", "-ldl", "-lpthread")


def measure(d):
    rng = random.Random(5702)
    jobs = [(q, mode) for q in range(2) for mode in MODES]
    with (d / "results.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["round", "both", "mode", "reps", "ns", "hwm_kib"])
        for r in range(ROUNDS):
            rng.shuffle(jobs)
            for q, mode in jobs:
                values = sp.check_output(
                    [d / mode, d / "data", str(q)], text=True
                ).split()
                w.writerow([r, q, mode, *values])
            out.flush()


def report(d):
    with (d / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(MODES) * 2 * ROUNDS
    for q in ["0", "1"]:
        times = {}
        for mode in MODES:
            part = [x for x in rows if x["both"] == q and x["mode"] == mode]
            assert [int(r["round"]) for r in part] == list(range(ROUNDS))
            times[mode] = [int(x["ns"]) / int(x["reps"]) / 1e6 for x in part]
            med = statistics.median(times[mode])
            print(
                q,
                mode,
                round(med, 4),
                statistics.median(int(x["hwm_kib"]) for x in part),
            )
        for mode in ("base", "manual"):
            ratios = [a / b for a, b in zip(times["effects"], times[mode])]
            print(
                "vs",
                mode,
                sum(x < 1 for x in ratios),
                round(100 * (statistics.median(ratios) - 1), 2),
            )


if __name__ == "__main__":
    for flags in (False, True):
        dest = HERE / "flags" if flags else HERE
        print(dest.name)
        if "--run" in sys.argv:
            with tempfile.TemporaryDirectory() as temp:
                d = Path(temp)
                dataset(d, flags)
                build(d, flags)
                measure(d)
                report(d)
                for name in ("results.csv", "trace.json", "sizes.json"):
                    (dest / name).write_bytes((d / name).read_bytes())
        else:
            report(dest)
