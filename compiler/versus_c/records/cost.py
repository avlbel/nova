"""Audit generated code, then time parsing and generation in balanced pairs."""

import argparse
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.calls.measure import read, write
from versus_c.pipeline.report import ratios
from versus_c.records.bench import COMPILERS
from versus_c.records.domain import HERE, TASKS, source
from versus_c.residue.kernels import digest

N, COPIES = 80, 10


def audit(modes, programs):
    for task, text in programs.items():
        default = Compiler(text)
        normal = default.build(True)
        for key, cls in modes.items():
            c = cls(text)
            code = c.build(True)
            assert c.info == default.info
            assert c.done.keys() == default.done.keys()
            assert all(c.done[k] == default.done[k] for k in c.done if k != "run")
            yield dict(
                task=task,
                mode=key,
                size=len(code.encode()),
                source=digest(text.encode()),
                payload=digest(code.encode()),
                plans=getattr(c, "plans", {}),
                calls=[(u.target, u.interval, end) for u, end in getattr(c, "inlined", ())],
                unchanged=c.done["run"] == default.done["run"],
                identical=code == normal,
            )


def schedule(modes, programs, seed):
    rng = Random(seed)
    keys = [(task, mode) for task in ("set", *programs) for mode in modes]
    orders = {k: rng.sample([0, 1] * (N // 2), N) for k in keys}
    for i in range(N):
        for task, mode in rng.sample(keys, len(keys)):
            yield dict(pair=i, task=task, mode=mode, flip=orders[task, mode][i])


def collect(root, modes, programs, seed):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    env = dict(cpu=0, seed=seed, rounds=N, copies=COPIES, python=platform.python_version())
    for name, value in (("env", env), ("audit", list(audit(modes, programs)))):
        (root / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    data = {
        "set": list(programs.values()) * COPIES,
        **{k: [v] * COPIES for k, v in programs.items()},
    }
    rows = []
    baseline = next(iter(modes))
    for plan in schedule(modes, programs, seed):
        times = [0, 0]
        texts = data[plan["task"]]
        for side in (plan["flip"], 1 - plan["flip"]):
            cls = modes[plan["mode"] if side else baseline]
            gc.collect()
            start = perf_counter_ns()
            for text in texts:
                cls(text).build(True)
            times[side] = perf_counter_ns() - start
        rows.append(dict(plan, left=times[0], right=times[1]))
    write(root / "pairs.csv", rows)


def report(root, modes, programs, seed):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["copies"], env["cpu"]) == (seed, N, COPIES, 0)
    info = list(audit(modes, programs))
    assert json.loads((root / "audit.json").read_text()) == json.loads(json.dumps(info))
    data = {}
    for plan, row in zip(schedule(modes, programs, seed), read(root / "pairs.csv"), strict=True):
        assert all(str(v) == row[k] for k, v in plan.items())
        x, y = int(row["left"]), int(row["right"])
        assert min(x, y) > 0
        data.setdefault((plan["task"], plan["mode"]), []).append((x, y, plan["flip"]))
    print("task mode ms_left ms_right delta first second BA AB C_bytes")
    for (task, mode), group in sorted(data.items()):
        size = sum(r["size"] for r in info if r["mode"] == mode and task in ("set", r["task"]))
        print(
            task,
            mode,
            *[round(median(r[k] for r in group) / 1e6 / COPIES, 4) for k in (0, 1)],
            *[round(100 * (v - 1), 2) for v in ratios(group)],
            size,
        )


def cli(folder="cost", modes=COMPILERS, seed=201222, programs=None):
    if programs is None:
        programs = {k: source(k) for k in TASKS}
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.new:
        collect(args.new, modes, programs, seed)
    report(args.new or HERE / folder, modes, programs, seed)


if __name__ == "__main__":
    cli()
