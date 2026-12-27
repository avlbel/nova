"""Pair the two C generators and isolate the cost of each object without linking."""
import argparse
import gc
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from common import (ROOT, ROUNDS, TASKS, PROFILES, check_row, fingerprint, read,
                    schedule, sections, setup, summary, verify, write)
from engine import emit, text

REPS = 12
PHASES = ("generate", *PROFILES)
SEEDS = (201711, 201712)


def sequence(seed):
    keys = [(task, phase, mode) for task in TASKS for phase in PHASES for mode in ("base", "map")]
    for i, j, (task, phase, mode), flip in schedule(keys, seed):
        yield dict(round=i, position=j, task=task, phase=phase, mode=mode, flip=flip)


def measure(tmp, phase, program, mode, c):
    if phase == "generate":
        gc.collect()
        start = perf_counter_ns()
        for _ in range(REPS):
            unit = emit(program, mode)
        ns = perf_counter_ns() - start
        assert unit == c
        return ns, unit.encode()
    (tmp / "work.c").write_text(c)
    cmd = [phase.split("-")[0], *PROFILES[phase], "-std=c11", "-c", "work.c", "-o", "work.o"]
    start = perf_counter_ns()
    # A blocking wait avoids rounding object times to CPython polling deadlines.
    sp.run(cmd, check=True, cwd=tmp)
    ns = perf_counter_ns() - start
    return ns, (tmp / "work.o").read_bytes()


def collect(root, seed):
    root.mkdir()
    (root/"env.json").write_text(json.dumps({**setup(seed), "copies": REPS}, indent=2)+"\n")
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        units, artifacts, rows, builds = {}, {}, [], []
        for task in TASKS:
            source = text(task)
            for mode in ("base", "map"):
                c = units[task, mode] = emit(source, mode)
                for phase in PHASES:
                    _, data = measure(tmp, phase, source, mode, c)
                    artifacts[task, mode, phase] = data
                    size = 0 if phase == "generate" else sections(tmp/"work.o")
                    builds.append(dict(task=task, mode=mode, phase=phase, size=len(data),
                                       text=size, source=fingerprint(source), digest=fingerprint(data)))
        write(root/"builds.csv", builds)
        for plan in sequence(seed):
            task, phase, flip = plan["task"], plan["phase"], plan["flip"]
            source = text(task)
            times = [0, 0]
            for i in (flip, 1-flip):
                mode = plan["mode"] if i else "base"
                times[i], data = measure(tmp, phase, source, mode, units[task, mode])
                assert data == artifacts[task, mode, phase]
            rows.append(dict(**plan, ns_a=times[0], ns_b=times[1]))
        write(root/"timing.csv", rows)


def replay(root, seed):
    env = json.loads((root/"env.json").read_text())
    verify(env, seed)
    assert env["copies"] == REPS
    records = read(root/"builds.csv")
    builds = {(r["task"], r["mode"], r["phase"]): r for r in records}
    assert len(records) == len(builds) == 2*len(TASKS)*len(PHASES)
    for task in TASKS:
        for mode in ("base", "map"):
            source = text(task)
            c = emit(source, mode)
            for phase in PHASES:
                row = builds[task, mode, phase]
                assert row["source"] == fingerprint(source)
                assert len(bytes.fromhex(row["digest"])) == 32
                if phase == "generate":
                    assert fingerprint(c) == row["digest"] and len(c.encode()) == int(row["size"])
                else:
                    assert 0 < int(row["text"]) < int(row["size"])
                if task == "branch":
                    assert row["digest"] == builds[task, "base", phase]["digest"]
    groups = {}
    for row, plan in zip(read(root/"timing.csv"), sequence(seed), strict=True):
        key = plan["task"], plan["phase"], plan["mode"]
        groups.setdefault(key, []).append(check_row(row, plan))
    return groups, builds


def report(root, seed):
    groups, builds = replay(root, seed)
    ratios = {}
    for (task, phase, mode), pairs in sorted(groups.items()):
        assert len(pairs) == ROUNDS
        scale = (REPS if phase == "generate" else 1)*1e6
        stats = summary(pairs)
        ratios[task, phase, mode] = stats[0]
        field = "size" if phase == "generate" else "text"
        print(task, phase, mode, *(f"{median(col)/scale:.4f}" for col in zip(*pairs)),
              *(f"{x:.4f}" for x in stats), *(builds[task, m, phase][field] for m in ("base", mode)))
    for task in TASKS:
        for cc in ("gcc", "clang"):
            a = ratios[task, cc+"-haswell", "map"]
            b = ratios[task, cc+"-scalar", "map"]
            print("removed", task, cc, f"{(a-b)/(a-1):.4f}" if a > 1.1 else "n/a")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    seed = SEEDS[args.second]
    root = args.new or ROOT / ("price2" if args.second else "price1")
    if args.new:
        collect(root, seed)
    report(root, seed)
