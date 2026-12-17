"""Measure the hot cost of opening two vs six unused frames on valid inputs."""

import csv
import random
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import HERE, SOURCE, Compiler, report


def variant(mode):
    c = Compiler(SOURCE, opt_ranges=True, loop_ir="portable", fuse_loops=True)
    code = c.build(True)
    for name, slots in (("compact", 2), ("split", 6)):
        start = code.index(f"int32_t fn_{name}(Array_0_i32 *src)")
        a = code.index("Array_0_i32 a0=open_", start)
        b = code.index("return (int32_t)total;", a)
        frames = code[a:b]
        assert frames.count("open_Array_0_i32") == frames.count("leave_frame") == slots
        if mode == "guard":
            # Keep original open/close sequence for cold or occupied lanes.
            test = " && ".join(
                f"(s[{i}].data && !s[{i}].depth && !s[{i}].top)" for i in range(slots)
            )
            frames = f"NStack *s=lanes_Array_0_i32; if (!({test})) {{\n{frames}}}\n"
        elif mode == "omit":
            # Timing control only. This deliberately loses stack diagnostics.
            frames = ""
        code = code[:a] + frames + code[b:]
    return code


def measure(d, path):
    modes = ["normal", "guard", "omit"]
    for mode in modes:
        (d / "generated.h").write_text(variant(mode))
        sp.run(
            [
                "cc",
                "-O3",
                "-march=native",
                "-I",
                d,
                "driver.c",
                "bridge.c",
                "-o",
                d / mode,
            ],
            check=True,
            cwd=HERE,
        )
    rng = random.Random(4792)
    xs = [rng.randrange(-512, 512) for _ in range(2**20 + 3)]
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["case", "n", "mode", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        for n in (0, 13, 64, 256, 1024, 4096, 65536, len(xs)):
            blob = struct.pack(f"<{n}i", *xs[:n])
            expected = sum(x + 21 for x in xs[:n] if x >= 0)
            reps = min(150000, max(5, 2**23 // max(1, n)))
            order = [(op, mode) for mode in modes for op in (2, 3)]
            for r in range(21):
                rng.shuffle(order)
                for op, mode in order:
                    case = ("compact" if op == 2 else "split") + str(n)
                    res = sp.check_output(
                        [d / mode, str(n), str(reps), str(op)], input=blob
                    )
                    ns, rss, vm, value = map(int, res.split())
                    if value != expected:
                        raise ValueError((case, mode, value, expected))
                    w.writerow([case, n, mode, r, reps, ns, rss, vm, value])
            out.flush()


if __name__ == "__main__":
    path = HERE / "frames.csv"
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), path)
    report(path)
