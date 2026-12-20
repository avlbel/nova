"""Report incremental IR analysis cost and cold CLI latency per checked output."""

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

from fusion_audit import CHOICES, RANGE, optimize, digest
from fusion_validate import generate
from keys import MULTI, SIMPLE, HERE
from price import TASKS as LEGACY, COPIES, ROUNDS
from versus_c.calls.measure import read, write
from versus_c.pipeline.report import ratios

SEED = 201251
TASKS = {k: LEGACY[k] for k in ("mixed", "queue", "refusal")}
TASKS.update(contract=RANGE, summary=MULTI, simple=SIMPLE)
COLD = ("mixed", "contract")
MODES = {"both": {}, **CHOICES}


def render(text, mode):
    c = optimize(text, compact=True, **MODES[mode])[0]
    return c.build(True)


def schedule():
    rng = Random(SEED)
    todo = [
        (key, mode, cli)
        for key in TASKS
        for mode in MODES
        for cli in range(1 + int(key in COLD))
    ]
    flips = {k: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for k in todo}
    for r in range(ROUNDS):
        for k in rng.sample(todo, len(todo)):
            task, mode, cli = k
            yield dict(pair=r, task=task, mode=mode, cli=cli, flip=flips[k][r])


def manifest():
    rows = {}
    for task, text in TASKS.items():
        modes = rows[task] = {}
        for mode, flags in MODES.items():
            c = optimize(text, compact=True, **flags)[0]
            code = c.build(True)
            applied = [k for k, t in c.trace.items() if t["fused"]]
            assert bool(applied) == (
                mode != "both"
                and (
                    task == "mixed"
                    or (mode == "stream" and task in ("summary", "simple"))
                )
            )
            modes[mode] = dict(
                hash=digest(code), size=len(code.encode()), applied=applied
            )
            if not applied:
                assert modes[mode]["hash"] == modes["both"]["hash"]
    return rows


def collect(folder):
    assert os.sched_getaffinity(0) == {0}
    folder.mkdir()
    data = manifest()
    env = dict(
        rounds=ROUNDS, copies=COPIES, seed=SEED, python=platform.python_version(), cpu=0
    )
    for name, value in (("audit", data), ("env", env)):
        (folder / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    rows = []
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova"
        for plan in schedule():
            task = plan["task"]
            text = TASKS[task]
            if plan["cli"]:
                path.write_text(text)
            elapsed = [0, 0]
            for side in (plan["flip"], 1 - plan["flip"]):
                mode = plan["mode"] if side else "both"
                gc.collect()
                start = perf_counter_ns()
                if plan["cli"]:
                    code = generate(path, mode)
                else:
                    for _ in range(COPIES):
                        code = render(text, mode)
                elapsed[side] = perf_counter_ns() - start
                assert digest(code) == data[task][mode]["hash"]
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
    assert manifest() == json.loads((folder / "audit.json").read_text())
    groups = {}
    for plan, row in zip(schedule(), read(folder / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        x, y = int(row["left"]), int(row["right"])
        assert min(x, y) > 0
        groups.setdefault((plan["cli"], plan["task"], plan["mode"]), []).append(
            (x, y, plan["flip"])
        )
    print(
        "path task mode base_ms mode_ms delta first_half second_half BA AB investigate"
    )
    for (cli, task, mode), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        scale = 1e6 * (1 if cli else COPIES)
        q = ratios(rows)
        print(
            "cli" if cli else "api",
            task,
            mode,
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
    report(args.new or HERE / "fusion_cost")
