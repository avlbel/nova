"""Local price of a second pair of processes. Only --out starts timing."""
import argparse
from functools import partial
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read, packed
from impact.returns.native import compiled
from impact.reuse.plan import analyze
from impact.staged.order import schedule
from impact.staged.study import corpus
from impact.transfer.study import request, verify_file

SEED, ROUNDS, WARM = 7902, 50, 5
NAMES = ("double", "middle", "late", "outside")


def measure(name, source, ref, expected, rng):
    a, b, entry, target = source
    plan = analyze(a, b, entry, target)
    with compiled(a, target) as old, compiled(b, target) as new:
        fetch = partial(request, old, new)
        methods = {m: partial(schedule, plan, m, 64, fetch) for m in ("packed", "split")}
        checked = {m: fn() for m, fn in methods.items()}
        for m, result in checked.items():
            row = expected[name, m]
            assert packed(result.selection.queries) == row["arguments"]
            assert packed(result.selection.xs) == row["xs"]
            assert len(result.batches[0]) == int(row["first"])
            assert all(pair == (ref(x, 0)[0], ref(x, 1)[0]) for x, pair in result.answers.items())
        order = checked["split"].batches
        assert len(order) == 2 and sum(map(len, order)) == 64

        def fixed(batches):
            answers = {}
            for xs in batches:
                answers.update(fetch(xs))
            return answers

        whole = [tuple(x for xs in order for x in xs)]
        methods.update(one=partial(fixed, whole), two=partial(fixed, order))
        checked.update(one=checked["split"].answers, two=checked["split"].answers)
        groups = [("fixed", "one", "two"), ("schedule", "packed", "split")]
        reverse = {}
        for label, *_ in groups:
            flags = [True, False]*(ROUNDS//2)
            rng.shuffle(flags)
            reverse[label] = flags
        for i in range(-WARM, ROUNDS):
            rng.shuffle(groups)
            for label, base, test in groups:
                rev = reverse[label][i]
                for pos, method in enumerate((test, base) if rev else (base, test)):
                    fn = methods[method]
                    start = perf_counter_ns()
                    value = fn()
                    elapsed = perf_counter_ns()-start
                    assert value == checked[method]
                    del value
                    if i >= 0:
                        yield dict(name=name, comparison=label, round=i, position=pos,
                                   method=method, ns=elapsed)


def generate(root):
    if not __debug__ or os.getenv("LANE_SANITIZE"):
        raise ValueError("timing requires assertions and no sanitizers")
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = dict(cpu=cpu, os=platform.platform(), python=platform.python_version(),
               compiler=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
               flags="-std=c11 -O2", seed=SEED, rounds=ROUNDS, warmup=WARM)
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith(("model name", "flags")):
            key, value = line.split(":", 1)
            env.setdefault(key.strip(), value.strip())
    expected = {(r["name"], r["method"]): r for r in read(HERE/"matrix.csv") if r["cap"] == "64"}
    rng = Random(SEED)
    rows = []
    for group, name, src, ref in corpus():
        if name in NAMES and group in ("paths", "new"):
            rows.extend(measure(name, src, ref, expected, rng))
    root.mkdir()
    verify_file(root, "latency.csv", rows, True)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def report(rows):
    assert len(rows) == len(NAMES)*ROUNDS*4
    for name in NAMES:
        for label, base, test in (("fixed", "one", "two"), ("schedule", "packed", "split")):
            sel = [r for r in rows if r["name"] == name and r["comparison"] == label]
            pairs = {(int(r["round"]), r["method"]): r for r in sel}
            assert len(pairs) == len(sel) == ROUNDS*2
            assert sum(int(r["position"]) for r in sel if r["method"] == base) == ROUNDS//2
            a, b = ([int(pairs[i, m]["ns"])/1e6 for i in range(ROUNDS)] for m in (base, test))
            d = [y-x for x, y in zip(a, b)]
            pct = [100*(y/x-1) for x, y in zip(a, b)]
            q, _, t = quantiles(pct, n=4, method="inclusive")
            print(f"{name} {label} ms {median(a):.3f} {median(b):.3f} diff {median(d):+.3f}"
                  f" percent {median(pct):+.2f} [{q:+.2f}, {t:+.2f}] wins {sum(v < 0 for v in d)}/{ROUNDS}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        generate(args.out)
    report(read((args.out or HERE)/"latency.csv"))
