"""Paired compiler and object costs. No driver, cached compiler or timed polling."""

import argparse
from collections import defaultdict
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from project import HERE, generate, optimize, bench
from split_cost import object_file, FLAGS, read, write, digest, ratios, BIND

SHELF = (HERE / "shelf.nova").read_text()
TASKS = {
    "page192": bench.source("page", True),
    "telemetry": bench.source("telemetry"),
    "shelf": SHELF,
    "clock": (HERE / "clock.nova").read_text(),
    "refuse": SHELF.replace("return q", "return p"),
    "store": BIND,
}
SEED = 201281
ROUNDS = 24
MODES = ("ir", "project")
STEPS = {"render": 5, "cc": 1, "clang": 1}


def render(text, mode):
    c = generate(text)[0] if mode == "project" else optimize(text, compact=True)[0]
    return c.build(True).encode()


def schedule(seed):
    rng = Random(seed)
    todo = [(task, b) for task in TASKS for b in MODES]
    flips = {x: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for x in todo}
    for i in range(ROUNDS):
        for task, b in rng.sample(todo, len(todo)):
            yield dict(pair=i, task=task, a="ir", b=b, flip=flips[task, b][i])


def manifest(work, emit, reference=render):
    result = {}
    for task, text in TASKS.items():
        path = work / (task + ".nova")
        path.write_text(text)
        for mode in MODES:
            data = emit(text, mode)
            assert data == reference(text, mode)
            chosen = b" *restrict nova_rows = " in data
            assert chosen == (mode == "project" and task not in ("refuse", "store"))
            if not chosen:
                assert data == render(text, "ir")
            r = dict(
                task=task,
                mode=mode,
                source=digest(text.encode()),
                code=digest(data),
                length=len(data),
            )
            for cc in ("cc", "clang"):
                _, r[cc] = object_file(work, cc, data, False)
                sections = sp.check_output(["size", "-A", work / "unit.o"], text=True)
                r[cc + "_text"] = next(
                    int(line.split()[1])
                    for line in sections.splitlines()
                    if line.split()[:1] == [".text"]
                )
            result[task, mode] = r
    return result


def collect(folder, emit, cli, seed, steps, reference):
    assert os.sched_getaffinity(0) == {0}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        refs = manifest(work, emit, reference)
        folder.mkdir()
        write(folder / "builds.csv", list(refs.values()))
        env = dict(
            cpu=0,
            python=platform.python_version(),
            seed=seed,
            rounds=ROUNDS,
            flags=FLAGS,
            steps=steps,
            tools={
                cc: sp.check_output([cc, "--version"], text=True).splitlines()[0]
                for cc in ("cc", "clang")
            },
        )
        (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        rows = []
        for plan in schedule(seed):
            row = dict(plan)
            for side in "ba" if plan["flip"] else "ab":
                task, mode = plan["task"], plan[side]
                text, ref = TASKS[task], refs[task, mode]
                path = work / (task + ".nova")
                data = emit(text, mode)
                gc.collect()
                for step, reps in steps.items():
                    key = step + "_" + side
                    if step in ("cc", "clang"):
                        row[key], sign = object_file(work, step, data, False)
                        assert sign == ref[step]
                    else:
                        start = perf_counter_ns()
                        for _ in range(reps):
                            code = (
                                emit(text, mode)
                                if step == "render"
                                else cli(path, mode)
                            )
                        row[key] = perf_counter_ns() - start
                        assert code == data
            rows.append(row)
        write(folder / "pairs.csv", rows)


def report(folder, emit, seed, steps):
    env = json.loads((folder / "env.json").read_text())
    assert (env["seed"], env["steps"], env["rounds"], env["flags"]) == (
        seed,
        steps,
        ROUNDS,
        FLAGS,
    )
    for (task, mode), r in zip(
        ((k, m) for k in TASKS for m in MODES), read(folder / "builds.csv"), strict=True
    ):
        assert (r["task"], r["mode"]) == (task, mode)
        code = emit(TASKS[task], mode)
        assert (
            r["source"] == digest(TASKS[task].encode())
            and r["code"] == digest(code)
            and int(r["length"]) == len(code)
        )
        print(
            task,
            mode,
            "C bytes, gcc/clang .text",
            len(code),
            r["cc_text"],
            r["clang_text"],
        )
    groups = defaultdict(list)
    for plan, row in zip(schedule(seed), read(folder / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        for step in steps:
            a, b = (int(row[step + "_" + side]) for side in "ab")
            assert min(a, b) > 0
            groups[plan["task"], plan["b"], step].append((a, b, plan["flip"]))
    print("task b step before_ms after_ms change% halves BA AB investigate")
    for (task, b, step), values in sorted(groups.items()):
        assert len(values) == ROUNDS and sum(r[2] for r in values) == ROUNDS // 2
        q = ratios(values)
        flag = abs(q[0] - 1) > 0.1 if b == "ir" else q[0] > 1.15 and min(q[1:]) > 1
        print(
            task,
            b,
            step,
            *(
                round(median(r[k] for r in values) / steps[step] / 1e6, 4)
                for k in (0, 1)
            ),
            *(round(100 * (v - 1), 2) for v in q),
            flag,
        )


def main(
    root=HERE / "project_cost",
    emit=render,
    cli=None,
    seed=SEED,
    steps=STEPS,
    reference=render,
):
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--match", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.new:
        collect(args.new, emit, cli, seed, steps, reference)
    folder = args.new or root
    report(folder, emit, seed, steps)
    if args.match:
        with tempfile.TemporaryDirectory() as tmp:
            expected = manifest(Path(tmp), emit, reference)
            assert read(folder / "builds.csv") == [
                {k: str(v) for k, v in row.items()} for row in expected.values()
            ]
            print("identical", len(expected))


if __name__ == "__main__":
    main()
