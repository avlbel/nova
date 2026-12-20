"""One compiler instance per generation. Compare the proof with identical forwarding."""

import argparse
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
from time import perf_counter_ns

from count_audit import TALLY, FILTER, SIMPLE, optimize, digest, HERE
from keys import MULTI
from price import COPIES, ROUNDS
from versus_c.pipeline.report import ratios
from versus_c.calls.measure import read, write

TASKS = dict(simple=SIMPLE, summary=MULTI, tally=TALLY, filter=FILTER)
SEED = 201253


def render(name, stream, proof):
    c, _ = optimize(TASKS[name], compact=True, stream=stream, prove_count=proof)
    return c.build(True)


def schedule():
    rng = Random(SEED)
    todo = [(name, s, proof) for name in TASKS for s in (0, 1) for proof in (0, 1)]
    flips = {k: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for k in todo}
    for r in range(ROUNDS):
        for k in rng.sample(todo, len(todo)):
            name, s, proof = k
            yield dict(pair=r, task=name, stream=s, proof=proof, flip=flips[k][r])


def manifest():
    result = {}
    for name in TASKS:
        for s in (0, 1):
            values = [digest(render(name, s, p)) for p in (False, True)]
            assert (values[0] == values[1]) == (name == "filter")
            result[f"{name}-{s}"] = values
    return result


def collect(folder):
    assert os.sched_getaffinity(0) == {0}
    folder.mkdir()
    data = manifest()
    env = dict(
        rounds=ROUNDS,
        copies=COPIES,
        seed=SEED,
        python=platform.python_version(),
        cpu=0,
        hashes=data,
    )
    (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    rows = []
    for plan in schedule():
        task, s = plan["task"], plan["stream"]
        elapsed = [0, 0]
        for side in (plan["flip"], 1 - plan["flip"]):
            prove = plan["proof"] and side
            gc.collect()
            start = perf_counter_ns()
            for _ in range(COPIES):
                code = render(task, s, prove)
            elapsed[side] = perf_counter_ns() - start
            assert digest(code) == data[f"{task}-{s}"][prove]
        rows.append(dict(plan, left=elapsed[0], right=elapsed[1]))
    write(folder / "pairs.csv", rows)


def report(folder):
    meta = json.loads((folder / "env.json").read_text())
    assert (meta["rounds"], meta["copies"], meta["seed"], meta["cpu"]) == (
        ROUNDS,
        COPIES,
        SEED,
        0,
    )
    assert manifest() == meta["hashes"]
    groups = {}
    for plan, row in zip(schedule(), read(folder / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        x, y = int(row["left"]), int(row["right"])
        assert min(x, y) > 0
        groups.setdefault((plan["task"], plan["stream"], plan["proof"]), []).append(
            (x, y, plan["flip"])
        )
    print(
        "task stream proof before_ms after_ms delta first_half second_half BA AB investigate"
    )
    for (task, stream, proof), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        q = ratios(rows)
        print(
            task,
            stream,
            proof,
            *(round(median(r[k] for r in rows) / (COPIES * 1e6), 4) for k in (0, 1)),
            *(round(100 * (v - 1), 2) for v in q),
            q[0] > 1.15 and min(q[1:]) > 1,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        collect(args.new)
    report(args.new or HERE / "count_cost")
