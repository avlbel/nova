"""Follow-up only. Isolate the filtered temporary and disable vectorization."""

import argparse
import random
import statistics as stats
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.bounds.measure import (
    BACKENDS, FLAGS, ROUNDS, TASKS, comparison, headers, inputs, loops, read,
    reference, sp, write,
)

SCALAR = {"gcc": ["-fno-tree-vectorize"], "clang": ["-fno-vectorize", "-fno-slp-vectorize"]}


def variants():
    for task, unit, a, b in [("count", "single", "ir", "bound"),
                              ("filter", "filter", "stream", "stream_bound")]:
        code = dict(headers(unit))
        for mode, header in [("before", code[a]), ("after", code[b])]:
            yield task, mode, header
            if task == "filter":
                # Manual C diagnostic for this i32 alone. sent still guards every read.
                assert header.count("int32_t forwarded;") == 1
                yield task, mode + "_init", header.replace("int32_t forwarded;", "int32_t forwarded=0;")


def cases():
    for task, order, data, reps in inputs():
        if task not in ("count", "filter") or order == "short":
            continue
        expected = reference(task, data)[0]
        modes = ["before", "after"]
        if task == "filter":
            modes.extend(["before_init", "after_init"])
        for cc in BACKENDS:
            for mode in modes:
                for opt in ("native", "scalar"):
                    yield (task, order, cc, mode, opt), (data, reps, expected)


def run(d):
    import os
    assert len(os.sched_getaffinity(0)) == 1
    d.mkdir()
    rng = random.Random(2105)
    edges = [[], [0], [1], [-1], [-2**31, 0, 2**31-1], [0]*256]
    edges += [[rng.randint(-2**31, 2**31-1) if i % 4 else 0 for i in range(n)]
              for n in (7, 8, 15, 16, 17, 31, 32, 33, 257, 1025)]
    programs = {}
    for task, mode, header in variants():
        path = d / (task + "-" + mode)
        path.mkdir()
        (path / "generated.h").write_text(header)
        for cc in BACKENDS:
            for opt, flags in [("native", []), ("scalar", SCALAR[cc])]:
                exe = programs[task, cc, mode, opt] = path / (cc + "-" + opt)
                sp.run([cc, *FLAGS, *flags, "-std=c11", "-I", path, loops.HERE / "driver.c",
                        loops.HERE / "bridge.c", "-o", exe], check=True)
                for xs in edges:
                    data = loops.pack(xs)
                    expected = reference(task, data)[0]
                    assert loops.invoke(exe, TASKS[task], data) == struct.pack("<Q", expected)
    jobs = dict(cases())
    rng = random.Random(2104)
    rows = []
    for r in range(ROUNDS):
        for key in rng.sample(list(jobs), len(jobs)):
            task, _, cc, mode, opt = key
            data, reps, expected = jobs[key]
            exe = programs[task, cc, mode, opt]
            ns, kb, got = map(int, loops.invoke(exe, TASKS[task], data, reps).split())
            assert got == expected
            rows.append([*key, r, reps, ns, kb])
    write(d / "diagnostic.csv", "task order cc mode opt round reps elapsed_ns peak_kib", rows)


def report(d):
    rows = read(d, "diagnostic.csv")
    rng = random.Random(2104)
    jobs = dict(cases())
    assert len(rows) == len(jobs) * ROUNDS
    times = {}
    for r in range(ROUNDS):
        for i, key in enumerate(rng.sample(list(jobs), len(jobs))):
            row = rows[len(jobs)*r+i]
            assert tuple(row[k] for k in ("task", "order", "cc", "mode", "opt")) == key
            assert int(row["round"]) == r and int(row["reps"]) == jobs[key][1]
            group = times.setdefault(key[:3], {})
            group.setdefault("-".join(key[3:]), []).append(int(row["elapsed_ns"]) / jobs[key][1] / 1000)
    for key, t in times.items():
        print(*key, {mode: round(stats.median(v), 3) for mode, v in t.items()})
        comparison(t, "after-scalar", "before-scalar")
        if key[0] == "filter":
            comparison(t, "after_init-native", "after-native")
            comparison(t, "after_init-native", "before-native")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    args = parser.parse_args()
    if args.run:
        run(args.run.resolve())
    report(args.run or HERE)
