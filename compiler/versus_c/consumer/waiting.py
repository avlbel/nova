"""Reproduce the older modules and compare only how the parent waits."""
import argparse
from itertools import product
import json
from pathlib import Path
from random import Random
import resource
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from common import ROOT, ROUNDS, check_row, fingerprint, read, setup, summary, write
from cost import OPTIONS_BY_PHASE, TASKS, payload

SEEDS = (201715, 201716)
PHASES = {p: flags for p, flags in OPTIONS_BY_PHASE.items() if p != "generate"}
METHODS = ("block", "poll")


def order(seed):
    rng = Random(seed)
    keys = list(product(TASKS, PHASES, ("base", "map")))
    choices = {}
    for key in keys:
        choices[key] = list(product((0, 1), repeat=3)) * (ROUNDS // 8)
        rng.shuffle(choices[key])
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, (task, phase, second) in enumerate(keys):
            first, ab, cd = choices[task, phase, second][i]
            for k, method in enumerate((first, 1-first)):
                yield dict(round=i, position=j, task=task, phase=phase, mode=second,
                           order=k, method=METHODS[method], flip=(ab, cd)[method])


def previous():
    a, b = [read(ROOT.parent / "prefix" / p / "builds.csv") for p in ("cost1", "cost2")]
    assert a == b
    old = {(r["task"], r["mode"], r["phase"]): r["digest"] for r in a}
    units = {(t, m): payload(x, m).encode() for t, x in TASKS.items() for m in ("base", "map")}
    for (task, mode), c in units.items():
        assert fingerprint(c) == old[task, mode, "generate"]
    return units, old


def child():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime+usage.ru_stime)*1e9)


def measure(tmp, units, old, task, mode, phase, method):
    (tmp / "unit.c").write_bytes(units[task, mode])
    args = [phase.split("-")[0], *PHASES[phase], "-std=c11", "-c", "unit.c", "-o", "unit.o"]
    limit = 30 if method == "poll" else None
    cpu = child()
    start = perf_counter_ns()
    sp.run(args, check=True, cwd=tmp, timeout=limit)
    wall = perf_counter_ns() - start
    cpu = child() - cpu
    assert fingerprint((tmp/"unit.o").read_bytes()) == old[task, mode, phase]
    return wall, cpu


def collect(root, seed):
    units, old = previous()
    env = setup(seed)
    env.update(flags=PHASES, methods=list(METHODS))
    root.mkdir()
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        for task, mode, phase in product(TASKS, ("base", "map"), PHASES):
            measure(tmp, units, old, task, mode, phase, "block")
        (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")
        rows = []
        for plan in order(seed):
            times = [None, None]
            for i in (plan["flip"], 1-plan["flip"]):
                mode = plan["mode"] if i else "base"
                times[i] = measure(tmp, units, old, plan["task"], mode, plan["phase"], plan["method"])
            (a, x), (b, y) = times
            rows.append(dict(**plan, ns_a=a, ns_b=b, cpu_a=x, cpu_b=y))
        write(root/"timing.csv", rows)


def replay(root, seed):
    previous()
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"], env["cpu"], env["flags"], env["rounds"], env["methods"]) == (
        seed, 0, PHASES, ROUNDS, list(METHODS))
    groups = {}
    for row, plan in zip(read(root/"timing.csv"), order(seed), strict=True):
        wall = check_row(row, plan)
        cpu = int(row["cpu_a"]), int(row["cpu_b"])
        assert min(cpu)>0
        key = plan["task"], plan["phase"], plan["mode"], plan["method"]
        groups.setdefault(key, []).append((wall, cpu))
    for rows in groups.values():
        assert len(rows) == ROUNDS
    return groups


def report(root, seed):
    groups = replay(root, seed)
    print("task phase second method wall-a-ms wall-b-ms median q1 q3 cpu-a-ms cpu-b-ms median q1 q3")
    for key, rows in sorted(groups.items()):
        print(*key, end=" ")
        for pairs in zip(*rows):
            print(*(f"{median(col)/1e6:.3f}" for col in zip(*pairs)),
                  *(f"{v:.4f}" for v in summary(pairs)), end=" ")
        print()
    for task in TASKS:
        items = [groups[task,"gcc-v3","map",method] for method in METHODS]
        a, b = (summary([wall for wall, _ in rows])[0] for rows in items)
        print("removed", task, f"{(b-a)/(b-1):.4f}" if b>=1.5 else "n/a")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    seed = SEEDS[args.second]
    root = args.new or ROOT / ("wait2" if args.second else "wait1")
    if args.new:
        collect(root, seed)
    report(root, seed)
