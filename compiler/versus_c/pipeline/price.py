"""Audit call-site proofs and measure Python generation of the original three modules."""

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
from versus_c.pipeline.measure import COMPILERS, HERE, TASKS, source
from versus_c.calls.measure import read, write
from versus_c.residue.kernels import digest

SEED, ROUNDS, COPIES = 201204, 80, 10


def audit():
    for task in TASKS:
        text = source(task)
        for mode, cls in COMPILERS.items():
            c = cls(text)
            code = c.build(True)
            if mode == "base":
                base, old = c, code
            uses = getattr(c, "uses", [])
            inlined = getattr(c, "inlined", [])
            assert base.info == c.info
            assert set(c.done) == set(base.done)
            assert all(c.done[k] == base.done[k] for k in c.done if k != "run")
            assert (code != old) == bool(uses)
            yield dict(
                task=task,
                mode=mode,
                source=digest(text.encode()),
                payload=digest(code.encode()),
                size=len(code.encode()),
                calls=sum(
                    c.done["run"].count("fn_" + name + "(") for name in c.done if name != "run"
                ),
                uses=[asdict(v) for v in uses],
                inlined=[(v.target, interval) for v, interval in inlined],
                checks=c.done["run"].count("check("),
            )


def schedule():
    rng = Random(SEED)
    flips = {key: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for key in COMPILERS}
    for i in range(ROUNDS):
        for key in rng.sample(list(COMPILERS), len(COMPILERS)):
            yield dict(pair=i, mode=key, flip=flips[key][i])


def collect(root):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    env = dict(cpu=0, seed=SEED, rounds=ROUNDS, copies=COPIES, python=platform.python_version())
    for name, value in (("env", env), ("proofs", list(audit()))):
        (root / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    data = [source(k) for k in TASKS] * COPIES
    times = []
    for plan in schedule():
        t = [0, 0]
        for side in (plan["flip"], 1 - plan["flip"]):
            cls = COMPILERS[plan["mode"] if side else "base"]
            gc.collect()
            start = perf_counter_ns()
            for src in data:
                cls(src).build(True)
            t[side] = perf_counter_ns() - start
        times.append(dict(plan, base=t[0], variant=t[1]))
    write(root / "pairs.csv", times)


def report(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["cpu"], env["seed"], env["rounds"], env["copies"]) == (0, SEED, ROUNDS, COPIES)
    proofs = list(audit())
    assert json.loads((root / "proofs.json").read_text()) == json.loads(json.dumps(proofs))
    groups = {key: [] for key in COMPILERS}
    for plan, r in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["base"]), int(r["variant"])
        assert min(x, y) > 0
        groups[plan["mode"]].append((x, y, plan["flip"]))
    for mode, rows in groups.items():
        selected = [r for r in proofs if r["mode"] == mode]
        print(
            mode,
            "bytes calls projected inlined checks",
            sum(r["size"] for r in selected),
            sum(r["calls"] for r in selected),
            sum(len(r["uses"]) for r in selected),
            sum(len(r["inlined"]) for r in selected),
            [r["checks"] for r in selected],
        )
        print(
            "ms per set",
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
    report(args.new or HERE / "price")
