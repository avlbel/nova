"""Repeated independent lowering and object emission, including the front end."""

import argparse
from collections import defaultdict
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from loop_time import BODIES, CHOICES, ROUNDS, program
from loops import lower
from runtime import HERE, write_object, target, digest, read
from versus_c.calls.measure import write
from versus_c.goose.series import summarize

SEED = 201294


def schedule(tasks=BODIES, choices=CHOICES, seed=SEED, rounds=ROUNDS):
    rng = Random(seed)
    keys = [(task, mode) for task in tasks for mode in choices]
    flips = {k: rng.sample([0, 1] * (rounds // 2), rounds) for k in keys}
    for i in range(rounds):
        for j, k in enumerate(rng.sample(keys, len(keys))):
            yield dict(round=i, position=j, task=k[0], mode=k[1], flip=flips[k][i])


def collect(path, refs, *, maker=program, plans=schedule, lowerer=lower):
    target()
    assert os.sched_getaffinity(0) == {0}
    out = []
    with tempfile.TemporaryDirectory() as work:
        obj = Path(work) / "work.o"
        sizes = {}

        def one(task, mode):
            text = maker(task, mode).text
            obj.unlink(missing_ok=True)
            begin = perf_counter_ns()
            ir = lowerer(text, mode)
            front = perf_counter_ns()
            write_object(ir, obj)
            stop = perf_counter_ns()
            assert digest(obj.read_bytes()) == refs[task, mode]
            return stop - begin, front - begin

        for key in refs:
            one(*key)
            lines = sp.check_output(["size", "-A", obj], text=True).splitlines()
            sizes[key] = next(
                int(r.split()[1]) for r in lines if r.split()[:1] == [".text"]
            )
        for plan in plans():
            task = plan["task"]
            row = dict(plan)
            for side in "ba" if plan["flip"] else "ab":
                mode = "llvm" if side == "a" else plan["mode"]
                row["total_" + side], row["front_" + side] = one(task, mode)
                row["text_" + side] = sizes[task, mode]
                row["obj_" + side] = refs[task, mode]
            out.append(row)
        write(path, out)


def main(
    tasks=BODIES,
    choices=CHOICES,
    folder="loops",
    default="loop_cost.csv",
    maker=program,
    plans=schedule,
    lowerer=lower,
):
    parser = argparse.ArgumentParser()
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--new", type=Path)
    choice.add_argument("--data", type=Path)
    p = parser.parse_args()
    if not __debug__ or p.new and p.new.exists():
        parser.error("keep assertions, use a fresh file")
    refs = {
        (r["case"], r["mode"]): r["obj"]
        for r in read(HERE / folder / "builds.csv")
        if r["mode"] in choices and r["tool"] == "gcc"
    }
    assert len(refs) == len(tasks) * len(choices)
    if p.new:
        collect(p.new, refs, maker=maker, plans=plans, lowerer=lowerer)
    groups = defaultdict(list)
    sizes = {}
    for plan, row in zip(plans(), read(p.new or p.data or HERE / default), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        task, mode = plan["task"], plan["mode"]
        for side, choice in (("a", "llvm"), ("b", mode)):
            key = (task, choice)
            assert row["obj_" + side] == refs[key]
            size = int(row["text_" + side])
            assert size > 0 and sizes.setdefault(key, size) == size
            assert 0 < int(row["front_" + side]) < int(row["total_" + side])
        for stage in ("total", "front"):
            a, b = (int(row[stage + "_" + s]) / 1e6 for s in "ab")
            groups[task, mode, stage].append((a, b, plan["flip"]))
    for (task, mode, stage), rows in sorted(groups.items()):
        print(
            task, mode, stage, sizes[task, "llvm"], sizes[task, mode], summarize(rows)
        )
    for mode in choices:
        print(
            "overall",
            mode,
            median(
                y / x
                for (k, m, s), rows in groups.items()
                if m == mode and s == "total"
                for x, y, _ in rows
            ),
        )


if __name__ == "__main__":
    main()
