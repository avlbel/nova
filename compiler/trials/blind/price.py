"""Report incremental Python cost on the four actual first submissions."""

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
from trials.blind.case import HERE, SEATS, TASKS, module, digest
from trials.blind.play import TraceCompiler, feedback, first_example, bounds_advice
from trials.blind.score import tables
from versus_c.calls.measure import read, write

SEED, ROUNDS, COPIES = 191285, 60, 10
MODES = ("base", "repeat_example", "repeat_scope", "single_example", "single_scope")


def subjects():
    _, grades = tables()
    result = []
    for m in TASKS:
        expressions = {
            code
            for (s, stage), (code, _) in grades.items()
            if stage == "first" and SEATS[s][2] == m
        }
        (code,) = expressions
        result.append((m, code, module(m, code)))
    return result


def generate(inputs, mode):
    m, expr, src = inputs
    compiler = (TraceCompiler if mode.startswith("single_") else Compiler)(src)
    code = compiler.build(True)
    message = ""
    if mode.startswith("repeat_"):
        message = feedback(m, expr, mode.split("_")[1])
    elif mode.startswith("single_"):
        message = first_example(compiler)
        if mode == "single_scope":
            message += "\n" + bounds_advice(compiler, m != "D")
    return code, compiler.info, message


def fingerprints():
    for item in subjects():
        code, info, _ = generate(item, "base")
        for arm in ("example", "scope"):
            a = generate(item, "repeat_" + arm)
            b = generate(item, "single_" + arm)
            assert a == b and a[:2] == (code, info)
            yield dict(
                module=item[0],
                source=digest(item[2]),
                mode=arm,
                c=digest(code),
                report=digest(a[2]),
            )


def schedule():
    rng = Random(SEED)
    flips = {}
    for mode in MODES:
        seq = [0, 1] * (ROUNDS // 2)
        rng.shuffle(seq)
        flips[mode] = seq
    for i in range(ROUNDS):
        for mode in rng.sample(MODES, len(MODES)):
            yield dict(round=i, mode=mode, flip=flips[mode][i])


def collect(root):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    data = subjects() * COPIES
    env = dict(cpu=0, seed=SEED, rounds=ROUNDS, copies=COPIES, python=platform.python_version())
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    write(root / "sources.csv", list(fingerprints()))
    rows = []
    for plan in schedule():
        t = [0, 0]
        for k in (plan["flip"], 1 - plan["flip"]):
            mode = plan["mode"] if k else "base"
            gc.collect()
            begin = perf_counter_ns()
            for item in data:
                generate(item, mode)
            t[k] = perf_counter_ns() - begin
        rows.append(dict(plan, base=t[0], variant=t[1]))
    write(root / "timing.csv", rows)


def check(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["copies"]) == (SEED, ROUNDS, COPIES)
    assert read(root / "sources.csv") == list(fingerprints())
    groups = {m: [] for m in MODES}
    for plan, record in zip(schedule(), read(root / "timing.csv"), strict=True):
        assert all(record[k] == str(v) for k, v in plan.items())
        x, y = int(record["base"]), int(record["variant"])
        assert min(x, y) > 0
        groups[plan["mode"]].append((x, y, plan["flip"]))
    for mode, rows in groups.items():
        print(
            mode,
            "ms/4",
            *[round(median(r[k] for r in rows) / 1e6 / COPIES, 3) for k in (0, 1)],
            "% all AB BA",
            *[
                round(100 * median(y / x - 1 for x, y, f in rows if flip in (None, f)), 2)
                for flip in (None, 0, 1)
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        collect(args.new)
    check(args.new or HERE / "price")
