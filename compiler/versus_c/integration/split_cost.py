"""Separate warm rendering, CLI latency and object-code generation."""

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

from ir_cost import HERE, SENSOR, FILTER, BIND, read, write, ratios
from split_audit import OPTIONS, optimize
from split_check import OPTIONS as MODES, emit_flags
from twins import CALLER
from versus_c.residue.kernels import digest, FLAGS

TASKS = dict(sensor=SENSOR, twins=SENSOR + CALLER, filter=FILTER, store=BIND)
SEED = 201269
ROUNDS = 32
COPIES = 5
STEPS = ("render", "cli", "cc", "clang")


def render(task, mode):
    c, _ = optimize(TASKS[task], split_frame=mode == "split", **OPTIONS)
    return c.build(True).encode()


def schedule():
    rng = Random(SEED)
    todo = [(task, b) for task in TASKS for b in ("fused", "split")]
    flips = {key: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for key in todo}
    for i in range(ROUNDS):
        for task, b in rng.sample(todo, len(todo)):
            yield dict(pair=i, task=task, a="fused", b=b, flip=flips[task, b][i])


def object_file(work, cc, data, poll):
    target = work / "unit.o"
    start = perf_counter_ns()
    sp.run(
        [cc, *FLAGS, "-std=c11", "-x", "c", "-c", "-", "-o", target],
        input=data,
        check=True,
        timeout=60 if poll else None,
    )
    elapsed = perf_counter_ns() - start
    return elapsed, digest(target.read_bytes())


def manifest(work, poll):
    rows = []
    for task, text in TASKS.items():
        path = work / (task + ".nova")
        path.write_text(text)
        for mode in ("fused", "split"):
            code = render(task, mode)
            assert code == emit_flags(path, MODES[mode]).encode()
            chosen = b"return nova_slow_" in code
            assert chosen == (mode == "split" and task in ("sensor", "twins"))
            if not chosen:
                assert code == render(task, "fused")
            row = dict(
                task=task,
                mode=mode,
                source=digest(text.encode()),
                code=digest(code),
                length=len(code),
            )
            for cc in STEPS[2:]:
                _, row[cc] = object_file(work, cc, code, poll)
                sections = sp.check_output(["size", "-A", work / "unit.o"], text=True)
                row[cc + "_text"] = next(
                    int(line.split()[1])
                    for line in sections.splitlines()
                    if line.split()[:1] == [".text"]
                )
            rows.append(row)
    return rows


def measure(work, task, mode, ref, poll):
    gc.collect()
    path = work / (task + ".nova")
    start = perf_counter_ns()
    for _ in range(COPIES):
        code = render(task, mode)
    times = dict(render=perf_counter_ns() - start)
    assert digest(code) == ref["code"]
    start = perf_counter_ns()
    actual = emit_flags(path, MODES[mode]).encode()
    times["cli"] = perf_counter_ns() - start
    assert actual == code
    for cc in STEPS[2:]:
        times[cc], key = object_file(work, cc, actual, poll)
        assert key == ref[cc]
    return times


def collect(folder, poll):
    assert os.sched_getaffinity(0) == {0}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        rows = manifest(work, poll)
        folder.mkdir()
        write(folder / "builds.csv", rows)
        env = dict(
            cpu=0,
            poll=poll,
            python=platform.python_version(),
            seed=SEED,
            flags=FLAGS,
            rounds=ROUNDS,
            copies=COPIES,
            tools={
                cc: sp.check_output([cc, "--version"], text=True).splitlines()[0]
                for cc in STEPS[2:]
            },
        )
        (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        refs = {(r["task"], r["mode"]): r for r in rows}
        pairs = []
        for plan in schedule():
            result = dict(plan)
            for side in "ba" if plan["flip"] else "ab":
                k = plan["task"], plan[side]
                t = measure(work, *k, refs[k], poll)
                result.update({step + "_" + side: ns for step, ns in t.items()})
            pairs.append(result)
        write(folder / "pairs.csv", pairs)


def report(folder):
    meta = json.loads((folder / "env.json").read_text())
    assert (meta["seed"], meta["rounds"], meta["copies"], meta["flags"]) == (
        SEED,
        ROUNDS,
        COPIES,
        FLAGS,
    )
    for (task, mode), r in zip(
        ((t, m) for t in TASKS for m in ("fused", "split")),
        read(folder / "builds.csv"),
        strict=True,
    ):
        assert (r["task"], r["mode"]) == (task, mode)
        assert r["source"] == digest(TASKS[task].encode())
        code = render(task, mode)
        assert r["code"] == digest(code) and int(r["length"]) == len(code)
        print(
            task,
            mode,
            "C bytes, gcc/clang .text",
            len(code),
            r["cc_text"],
            r["clang_text"],
        )
    print("poll", meta.get("poll", True))
    cluster = 0
    groups = defaultdict(list)
    for plan, row in zip(schedule(), read(folder / "pairs.csv"), strict=True):
        cluster += abs(int(row["clang_a"]) - 114000000) <= 1000000
        assert all(row[k] == str(v) for k, v in plan.items())
        for step in STEPS:
            a, b = (int(row[step + "_" + s]) for s in "ab")
            assert min(a, b) > 0
            groups[plan["task"], plan["b"], step].append((a, b, plan["flip"]))
    print("clang at 114±1 ms", cluster, "/", ROUNDS * len(TASKS) * 2)
    print("task b step before_ms after_ms change% halves BA AB investigate")
    for (task, b, step), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        q = ratios(rows)
        scale = 1e6 * (COPIES if step == "render" else 1)
        flag = abs(q[0] - 1) > 0.1 if b == "fused" else q[0] > 1.15 and min(q[1:]) > 1
        print(
            task,
            b,
            step,
            *(round(median(r[k] for r in rows) / scale, 4) for k in (0, 1)),
            *(round(100 * (v - 1), 2) for v in q),
            flag,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    p.add_argument(
        "--poll", action="store_true", help="repeat the initial timeout control"
    )
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        collect(args.new, args.poll)
    report(args.new or HERE / ("split_cost" if args.poll else "split_wait"))
