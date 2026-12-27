"""Replayed paired generation and isolated compilation of the five library inputs."""
import argparse
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from check import KNOWN, OPTIONS, PIE, ROOT, fixture, lower, reference
from versus_c.calls.measure import environment, read, write

TASKS = {k: v.text for k, v in KNOWN.items()} | {"branch": fixture("branch")}
OPTIONS_BY_PHASE = {"generate": [], "gcc": PIE, "clang": PIE, "gcc-v3": OPTIONS, "clang-v3": OPTIONS}
ROUNDS = 24
REPS = 12


def plan(seed):
    rng = Random(seed)
    keys = [(k, phase, b) for k in TASKS for phase in OPTIONS_BY_PHASE for b in ("base", "map")]
    flips = {}
    for key in keys:
        bits = [0, 1] * (ROUNDS // 2)
        rng.shuffle(bits)
        flips[key] = bits
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, key in enumerate(keys):
            k, phase, b = key
            yield dict(round=i, position=j, task=k, phase=phase, b=b, flip=flips[key][i])


def payload(text, mode):
    return reference(text) if mode == "base" else lower(text)[0]


def generate(tmp, phase, text, mode, c):
    if phase == "generate":
        gc.collect()
        start = perf_counter_ns()
        for _ in range(REPS):
            unit = payload(text, mode)
        ns = perf_counter_ns() - start
        assert unit == c
        return ns, unit.encode()
    (tmp / "unit.c").write_text(c)
    cmd = [phase.split("-")[0], *OPTIONS_BY_PHASE[phase], "-std=c11", "-c", "unit.c", "-o", "unit.o"]
    start = perf_counter_ns()
    sp.run(cmd, check=True, timeout=30, cwd=tmp)
    ns = perf_counter_ns() - start
    return ns, (tmp / "unit.o").read_bytes()


def measure(seed, root):
    os.sched_setaffinity(0, {0})
    env = environment(0)
    env.update(flags=OPTIONS_BY_PHASE, seed=seed, rounds=ROUNDS, repetitions=REPS)
    root.mkdir()
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        units, artifacts, rows, builds = {}, {}, [], []
        for k, text in TASKS.items():
            for mode in ("base", "map"):
                c = units[k, mode] = payload(text, mode)
                for phase in OPTIONS_BY_PHASE:
                    _, data = generate(tmp, phase, text, mode, c)
                    artifacts[k, mode, phase] = data
                    builds.append(dict(task=k, mode=mode, phase=phase, size=len(data),
                                       digest=sha256(data).hexdigest()))
        write(root / "builds.csv", builds)
        for conf in plan(seed):
            k, phase, flip = conf["task"], conf["phase"], conf["flip"]
            times = [0, 0]
            for i in (flip, 1 - flip):
                mode = conf["b"] if i else "base"
                times[i], data = generate(tmp, phase, TASKS[k], mode, units[k, mode])
                assert data == artifacts[k, mode, phase]
            rows.append(dict(**conf, ns_a=times[0], ns_b=times[1]))
        write(root / "timing.csv", rows)


def replay(seed, root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["flags"], env["rounds"], env["repetitions"]) == (
        seed, OPTIONS_BY_PHASE, ROUNDS, REPS)
    builds = read(root / "builds.csv")
    assert len(builds) == 2 * len(TASKS) * len(OPTIONS_BY_PHASE)
    for k, text in TASKS.items():
        for mode in ("base", "map"):
            c = payload(text, mode)
            for phase in OPTIONS_BY_PHASE:
                [row] = [r for r in builds if (r["task"], r["mode"], r["phase"]) == (k, mode, phase)]
                if phase == "generate":
                    assert sha256(c.encode()).hexdigest() == row["digest"] and len(c.encode()) == int(row["size"])
                else:
                    assert int(row["size"]) > 0
    groups = {}
    for row, conf in zip(read(root / "timing.csv"), plan(seed), strict=True):
        assert all(row[k] == str(v) for k, v in conf.items())
        key = row["task"], row["phase"], row["b"]
        x, y = int(row["ns_a"]), int(row["ns_b"])
        assert min(x, y) > 0
        groups.setdefault(key, []).append((x, y))
    for (task, phase, mode), pairs in groups.items():
        scale = (REPS if phase == "generate" else 1) * 1e6
        print(task, phase, mode, *(f"{median(col)/scale:.4f}" for col in zip(*pairs)),
              f"{median(b/a for a,b in pairs):.4f}")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--new", type=Path)
    args.add_argument("--second", action="store_true")
    opts = args.parse_args()
    if not __debug__:
        args.error("keep assertions")
    seed = 201686 + opts.second
    root = opts.new or ROOT / ("cost2" if opts.second else "cost1")
    if opts.new:
        measure(seed, root)
    replay(seed, root)
