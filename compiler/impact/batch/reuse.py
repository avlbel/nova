"""Two shared builds with or without repeated Nova front-end work."""
import argparse
import gc
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess as sp
import sys
import tracemalloc
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.audit.study import fixtures
from impact.batch.review import Check, Cost, evaluate, route
from impact.batch.study import HERE, ROUNDS, SIZES, attempt, hashes, plan, read, verify, write
from impact.checked import Checked
from impact.guards.study import DOMAIN
from impact.reuse.cases import NEGATIVE, sources
from nova01 import Compiler
from versus_c.goose.series import summarize

SEED = 191209
ROOT = HERE/"reuse"


def match_plan(a, b, entry, target, chains):
    raw = route(a, b, entry, target, chains)
    checked = [Checked(s) for s in (a, b)]
    assert [c.code for c in checked] == [Compiler(s).build(library=True) for s in (a, b)]
    reuse = route(*checked, entry, target, chains)
    assert raw.reason == reuse.reason
    if not raw.reason:
        assert raw.plan.summary() == reuse.plan.summary()
        if raw.delta is not None:
            assert raw.delta.summary() == reuse.delta.summary()
        else:
            assert raw.plan.delta.summary() == reuse.plan.delta.summary()
    return raw.reason


def transfer():
    prior = {(r["group"], r["name"]): r for r in read(HERE.parent/"audit/matrix.csv")}
    for group, name, (a, b, entry, target), _ in fixtures():
        chains = group == "chains"
        assert not match_plan(a, b, entry, target, chains)
        job = Check(entry, DOMAIN, None)
        left, right = evaluate((a,b), [job], target, chains, True, Cost(), reuse=True)[entry]
        row = prior.pop((group, name))
        assert (hashes(left), hashes(right)) == (row["before"], row["after"]), name
    assert not prior
    for name in sorted(NEGATIVE):
        assert match_plan(*sources(name), True), name
    assert [{k: str(v) for k,v in row.items()} for row in verify(reuse=True)] == read(HERE/"checks.csv")
    print("verified plans and all outcome hashes, including negative controls")


def footprint(n, reuse):
    """Separate untimed run. Count build() invocations and live Python allocations."""
    count = 0
    original = Compiler.build

    def counted(self, *args, **kwargs):
        nonlocal count
        count += 1
        return original(self, *args, **kwargs)

    gc.collect()
    with patch.object(Compiler, "build", counted):
        tracemalloc.start()
        try:
            answer = attempt(n, 1, reuse=reuse)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    return dict(entries=n, reuse=int(reuse), generated=count, peak_python_bytes=peak,
                digest=answer["digest"])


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
    expected = {int(r["entries"]): r["digest"] for r in read(HERE/"timing.csv")}
    for n in SIZES:
        for b in (0, 1):
            assert attempt(n, 1, reuse=b)["digest"] == expected[n]
    rows = []
    for i, j, n, b in plan(SEED):
        result = attempt(n, 1, reuse=b)
        assert result["digest"] == expected[n]
        rows.append(dict(round=i, position=j, entries=n, reuse=b, **result))
    memory = [footprint(n,b) for n in SIZES for b in (0,1)]
    assert all(r["digest"] == expected[r["entries"]] for r in memory)
    root.mkdir()
    write(root/"timing.csv", rows)
    write(root/"memory.csv", memory)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def report(root):
    expected = {int(r["entries"]): r["digest"] for r in read(HERE/"timing.csv")}
    rows = read(root/"timing.csv")
    memory = read(root/"memory.csv")
    assert len(memory) == 2*len(SIZES)
    for (i, j, n, b), row in zip(plan(SEED), rows, strict=True):
        assert [int(row[k]) for k in ("round", "position", "entries", "reuse")] == [i,j,n,b]
        assert int(row["builds"]) == 2 and int(row["launches"]) == 2*n+int(n >= 5)
        assert row["digest"] == expected[n] and int(row["ns"]) >= int(row["c_ns"]) > 0
    for n in SIZES:
        costs = [r for r in memory if int(r["entries"]) == n]
        assert [r["reuse"] for r in costs] == ["0","1"]
        assert all(r["digest"] == expected[n] for r in costs)
        print(n, "builds and Python bytes", [(r["generated"], r["peak_python_bytes"]) for r in costs])
        part = [r for r in rows if int(r["entries"]) == n]
        pairs = []
        for i in range(0, len(part), 2):
            a, b = sorted(part[i:i+2], key=lambda r: r["reuse"])
            pairs.append((int(a["ns"])/1e6, int(b["ns"])/1e6, int(part[i]["reuse"])))
        print(n, "total", summarize(pairs))
        print(n, "C ms", [round(median(int(r["c_ns"])/1e6 for r in part if r["reuse"] == flag),3)
                          for flag in ("0","1")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true")
    action.add_argument("--run", type=Path)
    opts = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if opts.verify:
        transfer()
    else:
        if opts.run:
            bench(opts.run)
        report(opts.run or ROOT)
