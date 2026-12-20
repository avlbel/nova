"""Compile-cost pairs with the same IR baselines as the runtime comparison."""

import argparse
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import tempfile
from time import perf_counter_ns

from count_cost import (
    COPIES,
    ROUNDS,
    TALLY,
    FILTER,
    SIMPLE,
    MULTI,
    HERE,
    read,
    write,
    digest,
    ratios,
)
from test_irreduce01 import SENSOR, BIND
from ir01 import optimize
from ir_check import emit


SEED = 201258
TASKS = dict(
    simple=SIMPLE, sensor=SENSOR, hash=MULTI, tally=TALLY, filter=FILTER, store=BIND
)
OPTS = {
    "both_count": {},
    "stream_count": {"stream": True},
    "sum": {"prove_sum": True},
    "fused": {"prove_sum": True, "stream": True},
    "joint": {"prove_sum": True, "reserve": "plain"},
    "view": {"prove_sum": True, "reserve": "view"},
}
PROCESS = (
    ("both_count", "both_count"),
    ("both_count", "sum"),
    ("sum", "joint"),
    ("joint", "view"),
    ("both_count", "view"),
    ("stream_count", "fused"),
)
CLI = (("both_count", "both_count"), ("both_count", "view"), ("stream_count", "fused"))


def render(name, mode):
    c, _ = optimize(TASKS[name], compact=True, prove_count=True, **OPTS[mode])
    return c.build(True)


def schedule():
    rng = Random(SEED)
    todo = [
        (name, cli, a, b)
        for name in TASKS
        for cli in (0, 1)
        if not cli or name in ("simple", "sensor", "filter", "store")
        for a, b in (CLI if cli else PROCESS)
    ]
    flips = {key: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for key in todo}
    for i in range(ROUNDS):
        for key in rng.sample(todo, len(todo)):
            name, cli, a, b = key
            yield dict(pair=i, task=name, cli=cli, a=a, b=b, flip=flips[key][i])


def hashes():
    return {name: {mode: digest(render(name, mode)) for mode in OPTS} for name in TASKS}


def collect(folder):
    assert os.sched_getaffinity(0) == {0}
    folder.mkdir()
    expected = hashes()
    env = dict(
        rounds=ROUNDS,
        copies=COPIES,
        seed=SEED,
        python=platform.python_version(),
        cpu=0,
        hashes=expected,
    )
    (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    rows = []
    with tempfile.TemporaryDirectory() as work:
        paths = {}
        for name, text in TASKS.items():
            path = paths[name] = Path(work) / (name + ".nova")
            path.write_text(text)
            for mode in OPTS:
                assert digest(emit(path, mode)) == expected[name][mode]
        for plan in schedule():
            task, cli = plan["task"], plan["cli"]
            elapsed = [0, 0]
            for side in (plan["flip"], 1 - plan["flip"]):
                gc.collect()
                mode = plan["ab"[side]]
                start = perf_counter_ns()
                if cli:
                    code = emit(paths[task], mode)
                else:
                    for _ in range(COPIES):
                        code = render(task, mode)
                elapsed[side] = perf_counter_ns() - start
                assert digest(code) == expected[task][mode]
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
    assert meta["hashes"] == hashes()
    groups = {}
    for plan, row in zip(schedule(), read(folder / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        x, y = int(row["left"]), int(row["right"])
        assert min(x, y) > 0
        key = tuple(plan[s] for s in ("task", "cli", "a", "b"))
        groups.setdefault(key, []).append((x, y, plan["flip"]))
    print(
        "task cli a b before_ms after_ms delta first_half second_half BA AB investigate"
    )
    for (task, cli, a, b), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        q = ratios(rows)
        scale = 1e6 if cli else COPIES * 1e6
        print(
            task,
            cli,
            a,
            b,
            *(round(median(r[k] for r in rows) / scale, 4) for k in (0, 1)),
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
    report(args.new or HERE / "ir_cost")
