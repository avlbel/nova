"""Measure generation and object cost separately for the two short-loop proposals."""
import argparse
from itertools import product
import json
from pathlib import Path
from statistics import median
import tempfile

from common import (ROOT, ROUNDS, TASKS, check_row, fingerprint, read, schedule,
                    sections, setup, summary, verify, write)
from engine import emit, text
from price import REPS, measure

SEEDS = (201717, 201718)
PHASES = ("generate", "gcc-normal", "gcc-haswell", "clang-normal", "clang-haswell")
MODES = ("base", "early", "shared")
PAIRS = (("base", "base"), ("base", "early"), ("base", "shared"), ("early", "shared"))


def sequence(seed):
    keys = list(product(TASKS, PHASES, PAIRS))
    for i, j, (task, phase, (a, b)), flip in schedule(keys, seed):
        yield dict(round=i, position=j, task=task, phase=phase, a=a, b=b, flip=flip)


def collect(root, seed):
    root.mkdir()
    env = setup(seed)
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        units, artifacts, builds, rows = {}, {}, [], []
        for task, mode in product(TASKS, MODES):
            source = text(task)
            c = units[task, mode] = emit(source, mode)
            for phase in PHASES:
                _, data = measure(tmp, phase, source, mode, c)
                artifacts[task, mode, phase] = data
                if task == "branch":
                    assert data == artifacts[task, "base", phase]
                size = 0 if phase == "generate" else sections(tmp/"work.o")
                builds.append(dict(task=task, mode=mode, phase=phase, size=len(data),
                                   text=size, source=fingerprint(source), digest=fingerprint(data)))
        write(root/"builds.csv", builds)
        for plan in sequence(seed):
            task, phase, flip = plan["task"], plan["phase"], plan["flip"]
            source = text(task)
            times = [0, 0]
            for i in (flip, 1-flip):
                mode = plan["ab"[i]]
                times[i], data = measure(tmp, phase, source, mode, units[task, mode])
                assert data == artifacts[task, mode, phase]
            rows.append(dict(**plan, ns_a=times[0], ns_b=times[1]))
        write(root/"timing.csv", rows)
    env.update(phases=PHASES, copies=REPS, builds=fingerprint((root/"builds.csv").read_bytes()),
               timing=fingerprint((root/"timing.csv").read_bytes()))
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def replay(root, seed):
    env = json.loads((root/"env.json").read_text())
    verify(env, seed)
    assert env["copies"] == REPS and env["phases"] == list(PHASES)
    for name in ("builds", "timing"):
        assert env[name] == fingerprint((root/f"{name}.csv").read_bytes())
    builds = {}
    records = iter(read(root/"builds.csv"))
    for task, mode in product(TASKS, MODES):
        source = text(task)
        c = emit(source, mode).encode()
        for phase in PHASES:
            row = next(records)
            assert (row["task"], row["mode"], row["phase"]) == (task, mode, phase)
            assert row["source"] == fingerprint(source) and len(bytes.fromhex(row["digest"])) == 32
            if phase == "generate":
                assert row["digest"] == fingerprint(c) and int(row["size"]) == len(c)
                assert int(row["text"]) == 0
            else:
                assert 0 < int(row["text"]) < int(row["size"])
            builds[task, mode, phase] = row
            if task == "branch":
                assert row == dict(builds[task, "base", phase], mode=mode)
    assert next(records, None) is None
    groups = {}
    for row, plan in zip(read(root/"timing.csv"), sequence(seed), strict=True):
        key = plan["task"], plan["phase"], plan["a"], plan["b"]
        groups.setdefault(key, []).append(check_row(row, plan))
    assert all(len(pairs) == ROUNDS for pairs in groups.values())
    return groups, builds


def report(root, seed):
    groups, builds = replay(root, seed)
    print("task phase A B ms_A ms_B median_B/A q1 q3 bytes_A bytes_B size_B/A limits")
    for (task, phase, a, b), pairs in sorted(groups.items()):
        scale = (REPS if phase == "generate" else 1)*1e6
        field = "size" if phase == "generate" else "text"
        x, y = (int(builds[task, mode, phase][field]) for mode in (a, b))
        stats = summary(pairs)
        ratio = stats[0]
        flags = []
        if a == b and not .95 <= ratio <= 1.05:
            flags.append("noise")
        if a == "base" and a != b and ratio > 1.10:
            flags.append("above-base")
        if a == "early" and task != "branch" and phase.endswith("-haswell"):
            if ratio > .90:
                flags.append("time")
            if 100*y > 85*x:
                flags.append("size")
        print(task, phase, a, b, *(f"{median(col)/scale:.4f}" for col in zip(*pairs)),
              *(f"{v:.4f}" for v in stats), x, y, f"{y/x:.4f}", ",".join(flags) or "-")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    seed = SEEDS[args.second]
    root = args.new or ROOT / ("short-cost2" if args.second else "short-cost1")
    if args.new:
        collect(root, seed)
    report(root, seed)
