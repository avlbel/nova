"""Empty frames in checked, fused Nova pipelines. Linux x86-64."""

import csv
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHAINS = HERE.parent / "chains"
sys.path.insert(0, str(CHAINS))
from frames import variant
from run import SOURCE, Compiler, build

MODES = ("normal", "guard", "linear", "cached", "omit")
OTHERS = ("c", "cpp", "rust", "goose")
STATES = ("cold", "owner", "holes", "busy24", "fresh", "owner_only", "alternating")


def generate(mode):
    if mode in ("normal", "guard", "omit"):
        return variant(mode)
    c = Compiler(
        SOURCE, opt_ranges=True, loop_ir="portable", fuse_loops=True, elide_frames=True
    )
    s = c.build(True)
    if mode == "linear":
        # Control: always walk the lanes, even on a hit.
        assert s.count("if (ready_Array_0_i32 < ") == 10
        s = s.replace("if (ready_Array_0_i32 < ", "if (0 < ")
    return s


def compile_all(d, repeat):
    if repeat:
        apps = {}
    else:
        native = build(d)
        apps = {k: native[k] for k in OTHERS}
    for mode in ("normal", "cached") if repeat else MODES:
        (d / "generated.h").write_text(generate(mode))
        apps[mode] = d / mode
        for output, src in [
            (mode, [CHAINS / "driver.c", CHAINS / "bridge.c"]),
            ("state_" + mode, ["states.c", "host.c"]),
        ]:
            sp.run(
                ["cc", "-O3", "-march=native", "-I", d, *src, "-o", d / output],
                cwd=HERE,
                check=True,
            )
    return apps


def measure(d, path, repeat):
    apps = compile_all(d, repeat)
    rng = random.Random(4792)
    xs = [rng.randrange(-512, 512) for _ in range(2**20 + 3)]
    cases = []
    for n in (0, 1, 13, 64, 256, 1024, 4096, len(xs)):
        reps = min(200000, max(5, 2**23 // max(1, n)))
        for op in (2, 3):
            cases.append(("compact" if op == 2 else "split", op, n, reps))
    for op, k in enumerate(STATES):
        cases.append((k, op, 13, 1 if k == "cold" else 100000))
    if repeat:
        cases = [
            (k, op, n, 1_000_000 if n == 13 else 64)
            for k, op, n, _ in cases
            if k in ("compact", "split") and n in (13, len(xs))
        ]
    blobs = {n: struct.pack(f"<{n}i", *xs[:n]) for _, _, n, _ in cases}
    sums = {n: sum(x + 21 for x in xs[:n] if x >= 0) for n in blobs}
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["case", "n", "mode", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        for r in range(41 if repeat else 21):
            rng.shuffle(cases)
            for k, op, n, reps in cases:
                state = k in STATES
                order = list(MODES if state else apps)
                rng.shuffle(order)
                expected = xs[0] if k == "owner_only" else sums[n]
                for mode in order:
                    app = d / ("state_" + mode) if state else apps[mode]
                    parts = list(
                        map(
                            int,
                            sp.check_output(
                                [app, str(n), str(reps), str(op)], input=blobs[n]
                            ).split(),
                        )
                    )
                    if state:
                        ns, result = parts
                        rss = vm = ""
                        if result != expected * reps:
                            raise ValueError((k, mode, result, expected))
                    else:
                        ns, rss, vm, result = parts
                        if result != expected:
                            raise ValueError((k, mode, result, expected))
                    w.writerow([k, n, mode, r, reps, ns, rss, vm, expected])
            out.flush()
            print(r + 1, flush=True)


def report(path):
    groups = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault((row["case"], int(row["n"])), {}).setdefault(
                row["mode"], []
            ).append(int(row["ns"]) / int(row["reps"]))
    print(
        "ns/call",
        *[m for m in (*MODES, *OTHERS) if any(m in v for v in groups.values())],
    )
    for k, data in sorted(groups.items()):
        print(
            *k,
            *[
                round(statistics.median(data[m]), 2)
                for m in (*MODES, *OTHERS)
                if m in data
            ],
        )


if __name__ == "__main__":
    repeat = "--repeat" in sys.argv
    path = HERE / ("repeat.csv" if repeat else "results.csv")
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), path, repeat)
    report(path)
