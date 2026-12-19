"""Independent outcome checks and paired latency of sharing the compilation."""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.batch.review import Cost, contract, evaluate, inspect, parse
from impact.returns.effects import Trap
from impact.witness.probe import encoded
from trials.tasks import render
from trials.window.play import TASKS
from versus_c.calls.measure import paired, write

SIZES = (1, 4, 12)
ROUNDS, SEED = 20, 191207


def bundle(count=12, narrow=False):
    first = next(iter(TASKS.values()))
    selected = list(TASKS.items())[:count]
    consumers = {name: t.consumer for name, t in selected}
    sources = [render(dict(core=body, **consumers)).encode()
               for body in (first.before, first.after)]
    checks = []
    for name, t in selected:
        assert (first.before, first.after) == (t.before, t.after)
        row = dict(entry=name, lo=0, hi=2047 if narrow else t.limit)
        if t.change:
            row["change"] = list(t.change)
        checks.append(row)
    return sources, dict(target="core", checks=checks)


def example(root):
    root.mkdir()
    raw, spec = bundle()
    for name, src in zip(("before", "after"), raw, strict=True):
        (root/(name+".nova")).write_bytes(src)
    (root/"request.json").write_text(json.dumps(spec, indent=2)+"\n")


def hashes(values):
    return sha256(json.dumps(list(map(encoded, values)), separators=(",", ":")).encode()).hexdigest()


def verify(*, reuse=False):
    from trials.window.oracle import value, violations
    errors = violations()
    rows = []
    for narrow in (True, False):
        raw, spec = bundle(narrow=narrow)
        texts = [s.decode() for s in raw]
        jobs = parse(spec)
        # One source location changes when all consumers live in one module.
        assert all(t.splitlines()[31] == "let price = 91 / normalized" for t in texts)
        isolated, shared = [evaluate(texts, jobs, "core", True, mode, Cost(), reuse=reuse)
                            for mode in (False, True)]
        assert isolated == shared
        for job in jobs:
            name = job.entry
            actual = shared[name]
            assert not isinstance(actual, str), (name, actual)
            for rev, vector in enumerate(actual):
                expected = [value(name, x, rev) for x in job.domain]
                if name == "ember" and rev:
                    assert expected[157] == Trap("zero divisor", "8:13")
                    expected[157] = Trap("zero divisor", "32:13")
                assert vector == expected, (name, rev)
            result = contract(job, *actual)
            wrong = sorted(x for x in errors[name] if x in job.domain)
            assert bool(wrong) == (result["status"] == "violation")
            rows.append(dict(entry=name, scope="narrow" if narrow else "requested",
                             count=len(job.domain), failures=len(wrong),
                             first=wrong[0] if wrong else "-", status=result["status"],
                             before=hashes(actual[0]), after=hashes(actual[1])))
    return rows


def plan(seed=SEED):
    rng = Random(seed)
    flips = {}
    for n in SIZES:
        flags = [0, 1]*(ROUNDS//2)
        rng.shuffle(flags)
        flips[n] = flags
    sizes = list(SIZES)
    for i in range(ROUNDS):
        rng.shuffle(sizes)
        for pos, n in enumerate(sizes):
            for bit in (flips[n][i], 1-flips[n][i]):
                yield i, pos, n, bit


def attempt(n, bit, *, reuse=False):
    raw, spec = bundle(n)
    cost = Cost()
    start = perf_counter_ns()
    code, report = inspect(raw, spec, run=True, chains=True, shared=bool(bit), cost=cost, reuse=reuse)
    total = perf_counter_ns()-start
    assert code == 1 and len(report["checks"]) == n
    assert cost.builds == (2 if bit else 2*n)
    assert cost.launches == 2*n+int(n >= 5)
    return dict(ns=total, c_ns=cost.compile_ns, builds=cost.builds, launches=cost.launches,
                digest=sha256(json.dumps(report, sort_keys=True).encode()).hexdigest())


def bench(root):
    if root.exists() or os.getenv("LANE_SANITIZE"):
        raise ValueError("use a new folder without sanitizers")
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = dict(cpu=cpu, system=platform.platform(), python=platform.python_version(), seed=SEED,
               rounds=ROUNDS, flags="-std=c11 -O2",
               cc=sp.check_output(["cc", "--version"], text=True).splitlines()[0],
               model=next(s.split(":", 1)[1].strip() for s in Path("/proc/cpuinfo").read_text()
                          .splitlines() if s.startswith("model name")))
    checks = verify()
    warm = {n: [attempt(n, b)["digest"] for b in (0, 1)] for n in SIZES}
    assert all(x == y for x, y in warm.values())
    rows = []
    for i, pos, n, b in plan():
        r = attempt(n, b)
        assert r["digest"] == warm[n][0]
        rows.append(dict(round=i, position=pos, entries=n, shared=b, **r))
        if pos == 2 and len(rows) % 6 == 0:
            print("round", i+1, file=sys.stderr, flush=True)
    root.mkdir()
    write(root/"checks.csv", checks)
    write(root/"timing.csv", rows)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def report(root):
    checks = read(root/"checks.csv")
    assert len(checks) == 24
    for scope in ("narrow", "requested"):
        block = [r for r in checks if r["scope"] == scope]
        assert [r["entry"] for r in block] == list(TASKS)
        print(scope, sum(int(r["count"]) for r in block), "violations",
              [r["entry"] for r in block if int(r["failures"])])
    rows = read(root/"timing.csv")
    for (i, j, n, b), row in zip(plan(), rows, strict=True):
        assert [int(row[k]) for k in ("round", "position", "entries", "shared")] == [i,j,n,b]
        assert int(row["builds"]) == (2 if b else 2*n)
        assert int(row["launches"]) == 2*n+int(n >= 5)
        assert int(row["ns"]) >= int(row["c_ns"]) > 0
    for n in SIZES:
        part = [r for r in rows if int(r["entries"]) == n]
        assert len({r["digest"] for r in part}) == 1
        for metric in ("ns", "c_ns"):
            a, b = [[int(r[metric])/1e6 for r in part if r["shared"] == s] for s in ("0", "1")]
            delta = [100*(y/x-1) for x, y in zip(a, b, strict=True)]
            groups = [[v for v, r in zip(delta, part[::2], strict=True) if r["shared"] == s]
                      for s in ("0", "1")]
            print(n, metric, f"{median(a):.3f} {median(b):.3f}", paired(a,b),
                  "AB BA", *(round(median(g), 2) for g in groups))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--example", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--run", type=Path)
    opts = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if opts.example:
        example(opts.example)
    elif opts.verify:
        data = [{k: str(v) for k,v in row.items()} for row in verify()]
        assert data == read(HERE/"checks.csv")
        print("all observations verified")
    else:
        if opts.run:
            bench(opts.run)
        report(opts.run or HERE)
