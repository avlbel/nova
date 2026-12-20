"""Compiler-only time, including parsing. Batch the original three programs."""

import argparse
from dataclasses import asdict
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
from versus_c.pipeline.measure import HERE, TASKS, source
from versus_c.pipeline.proofs import typed, ForceNarrow, ForceSplit
from versus_c.pipeline.report import part
from versus_c.residue.kernels import digest

ROUNDS, COPIES = 80, 10
PROOFS = {
    "force32": (ForceNarrow, source),
    "partition": (ForceSplit, source),
    "field": (ForceNarrow, typed),
    "proof": (ForceSplit, typed),
}


def audit(modes):
    for mode, (cls, program) in modes.items():
        for task in TASKS:
            text = program(task)
            original = Compiler(text)
            original.build(True)
            compiler = cls(text)
            code = compiler.build(True)
            assert compiler.info == original.info
            assert set(compiler.done) == set(original.done)
            assert all(compiler.done[k] == original.done[k] for k in original.done if k != "run")
            yield dict(
                mode=mode,
                task=task,
                source=digest(text.encode()),
                payload=digest(code.encode()),
                size=len(code.encode()),
                calls=[asdict(v) for v, _ in getattr(compiler, "inlined", ())],
                proofs=[asdict(v) for v in getattr(compiler, "proofs", ())],
                plans=getattr(compiler, "plans", {}),
            )


def schedule(modes, seed):
    rng = Random(seed)
    flips = {k: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for k in modes}
    for i in range(ROUNDS):
        for key in rng.sample(list(modes), len(modes)):
            yield dict(pair=i, mode=key, flip=flips[key][i])


def collect(root, modes, seed):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    env = dict(cpu=0, seed=seed, rounds=ROUNDS, copies=COPIES, python=platform.python_version())
    for name, value in (("env", env), ("audit", list(audit(modes)))):
        (root / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    data = {k: [program(t) for t in TASKS] * COPIES for k, (_, program) in modes.items()}
    times = []
    for plan in schedule(modes, seed):
        t = [0, 0]
        for side in (plan["flip"], 1 - plan["flip"]):
            key = plan["mode"] if side else next(iter(modes))
            cls = modes[key][0]
            batch = data[key]
            gc.collect()
            start = perf_counter_ns()
            for src in batch:
                cls(src).build(True)
            t[side] = perf_counter_ns() - start
        times.append(dict(plan, base=t[0], variant=t[1]))
    write(root / "pairs.csv", times)


def report(root, modes, seed):
    env = json.loads((root / "env.json").read_text())
    assert (env["cpu"], env["seed"], env["rounds"], env["copies"]) == (0, seed, ROUNDS, COPIES)
    proofs = list(audit(modes))
    assert json.loads((root / "audit.json").read_text()) == json.loads(json.dumps(proofs))
    groups = {key: [] for key in modes}
    for plan, row in zip(schedule(modes, seed), read(root / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        x, y = int(row["base"]), int(row["variant"])
        assert min(x, y) > 0
        groups[plan["mode"]].append((x, y, plan["flip"]))
    for mode, rows in groups.items():
        selected = [r for r in proofs if r["mode"] == mode]
        print(
            mode,
            "bytes inlined partitions",
            sum(r["size"] for r in selected),
            sum(len(r["calls"]) for r in selected),
            sum(len(r["proofs"]) for r in selected),
        )
        print(
            "ms per set",
            *[round(median(r[k] for r in rows) / 1e6 / COPIES, 3) for k in (0, 1)],
            "% all halves BA AB",
            *[round(100 * median(y / x - 1 for x, y, _ in section), 2) for section in part(rows)],
        )


def cli(folder, modes, seed):
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        collect(args.new, modes, seed)
    report(args.new or HERE / folder, modes, seed)


if __name__ == "__main__":
    cli("budget", PROOFS, 201210)
