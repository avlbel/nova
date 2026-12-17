"""Diagnostic variants for the straight-line kernels only, after static assignment."""

import csv
import random
import re
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from bench import CASES, HERE, Compiler, expected, nova

MODES = ("normal", "aligned", "offset", "checked_once", "both")
TESTS = ("one", "six", "twenty")


def variant(case, mode):
    c = Compiler(nova(case), opt_ranges=True, static_lanes=True)
    s = c.build()
    if mode == "normal":
        return s
    # Identical extra allocation in each control. Preserve the logical limit.
    # The largest lane index is 20. Linux mmap, 64-byte steps for i32.
    assert case in TESTS and CASES[case] <= 20
    reserve = (
        "reserve_stack(s, NOVA_BASE(i), NOVA_LIMIT(int32_t), sizeof(int32_t), site);"
    )
    assert s.count(reserve) == 1
    stride = 16 if mode in ("offset", "both") else 0
    s = s.replace(
        reserve,
        f"""if (!s->data) {{
    reserve_stack(s, NULL, NOVA_LIMIT(int32_t)+512, sizeof(int32_t), site);
    s->data = (int32_t*)s->data + {stride}*i;
    s->capacity = NOVA_LIMIT(int32_t);
}}""",
    )
    if mode in ("checked_once", "both"):
        # n is exactly the number of pushes per root. There are no calls
        # or nested owners in the fill loop. Keep the original over-limit path.
        lines = re.findall(r'resize_frame\(v_a\d+\.frame,v_a\d+\.len\+1,"[^"]+"\);', s)
        assert len(lines) == CASES[case]
        checks = []
        for line in lines:
            checks.append(re.sub(r"v_a\d+\.len\+1", "(*v_xs).len", line))
            s = s.replace(line, "if (!fits) " + line)
        point = "size_t v_p="
        assert s.count(point) == 1
        prefix = (
            "int fits=(*v_xs).len<=NOVA_LIMIT(int32_t);\nif(fits){\n"
            + "\n".join(checks)
            + "\n}\n"
        )
        s = s.replace(point, prefix + point)
    return s


def measure(d, path):
    rng = random.Random(4379)
    xs = [rng.randrange(-128, 128) for _ in range(128)]
    cases = []
    apps = {}
    for case in TESTS:
        for mode in MODES:
            (d / "generated.h").write_text(variant(case, mode))
            apps[case, mode] = d / (case + "_" + mode)
            sp.run(
                [
                    "cc",
                    "-O3",
                    "-march=native",
                    "-I",
                    d,
                    "../chains/driver.c",
                    "bridge.c",
                    "-o",
                    apps[case, mode],
                ],
                cwd=HERE,
                check=True,
            )
        for n in (1, 13, 128):
            data = struct.pack(f"<{n}i", *xs[:n])
            reps = max(500, min(200000, 1_000_000 // (CASES[case] * n)))
            cases.append((case, n, data, reps, expected(case, xs[:n])))
    modes = list(MODES)
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["case", "n", "mode", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        for r in range(21):
            rng.shuffle(cases)
            for case, n, data, reps, value in cases:
                rng.shuffle(modes)
                for mode in modes:
                    ns, rss, vm, result = map(
                        int,
                        sp.check_output(
                            [apps[case, mode], str(n), str(reps), "0"], input=data
                        ).split(),
                    )
                    if result != value:
                        raise ValueError((mode, case, n, result, value))
                    w.writerow([case, n, mode, r, reps, ns, rss, vm, result])
            out.flush()


if __name__ == "__main__":
    path = HERE / "layout.csv"
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), path)
    groups = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            groups.setdefault((row["case"], int(row["n"])), {}).setdefault(
                row["mode"], []
            ).append(int(row["ns"]) / int(row["reps"]))
    print("ns/call", *MODES)
    for k, data in sorted(groups.items()):
        print(*k, *[round(statistics.median(data[m]), 2) for m in MODES])
