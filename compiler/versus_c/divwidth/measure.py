"""Fresh directories only. Adjacent AB or BA, acquisition order retained."""
import argparse
import csv
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from build import MODES, FOREIGN, CCS, REFS, assemble, targets, environment
from inputs import GRID, PROGRAMS, WRAP, ZERO, cases, expected

SEEDS = (28017, 28018)
ROUNDS = 30
COLUMNS = "round cc task n width left right ba reps left_ns right_ns left_kb right_kb value".split()
INTERNAL = (("base","base"), ("base","guarded"), ("base","lazy"), ("guarded","lazy"))


def groups():
    for cc in CCS:
        for task in PROGRAMS:
            for n, seed, w in (*GRID, ZERO):
                key = cc, task, n, w
                for pair in INTERNAL:
                    yield (*key, *pair)
                if n>=4096 and task in WRAP:
                    for ref in REFS:
                        for mode in MODES:
                            yield (*key, ref, mode)
        for kind in sorted(set(WRAP.values())):
            for n, seed, w in GRID:
                if n>=4096:
                    for mode in (*REFS, *(FOREIGN if cc=="gcc" else ())):
                        yield cc, kind, n, w, "c", mode


def plan(seed):
    rng = Random(seed)
    cells = list(groups())
    assert len(set(cells)) == len(cells)
    orders = {}
    for key in cells:
        order = [0, 1]*(ROUNDS//2)
        rng.shuffle(order)
        orders[key] = order
    for i in range(ROUNDS):
        rng.shuffle(cells)
        for key in cells:
            yield i, *key, orders[key][i]


def reps(task, n, w, right):
    if right=="zed":
        return 1
    # Cap linear-search controls and account for clearing the row storage.
    if task=="legacy":
        return max(1, 131072//max(1, n*(1+min(w,n)//16)))
    weight = (w//16 if task=="world" else w//3)
    return max(1, 131072//max(n+weight,1))


def target(cc, task, mode):
    return cc, task if mode in MODES else WRAP.get(task,task), mode


def verify(exe, task, mode):
    # The intentionally different persistent data structure in Zed makes
    # the longest random prefixes expensive. Include every timed point.
    rows = list(cases())
    if mode=="zed":
        rows = rows[:len(GRID)+1950]
    if mode in MODES:
        rows.append(ZERO)
    data = "".join(f"{n} {r} {w}\n" for n,r,w in rows)
    out = "".join(f"{expected(task,*args)}\n" for args in rows)
    test = sp.run([exe], input=data, capture_output=True, text=True)
    assert (test.returncode,test.stdout,test.stderr)==(0,out,""), (exe,test.stderr[:200])
    return len(rows)


def pair(apps, i, cc, task, n, w, left, right, ba):
    count = reps(task, n, w, right)
    args = [str(n), "42", str(w), str(count)]
    modes = (left,right)
    results = [None,None]
    correct = expected(task,n,42,w)
    for index in (ba, 1-ba):
        exe = apps[target(cc,task,modes[index])]
        test = sp.run([exe,*args], capture_output=True, text=True, check=True)
        assert not test.stderr, (exe,args,test.stderr)
        elapsed, value, peak = map(int,test.stdout.split())
        assert value == correct and elapsed>0 and peak>0, (exe,args,value,correct)
        results[index] = (elapsed,peak)
    (a,x),(b,y) = results
    return i,cc,task,n,w,left,right,ba,count,a,b,x,y,correct


def run(folder, seed, checks_only):
    folder.mkdir()
    with TemporaryDirectory() as work:
        apps = {}
        meta = dict(seed=seed, env=environment(), builds=[])
        for key in targets():
            exe = Path(work)/"-".join(key)
            apps[key] = exe
            result = assemble(exe, *key)
            result["checks"] = verify(exe,*key[1:])
            meta["builds"].append(result)
            print(exe.name, result["checks"], file=sys.stderr, flush=True)
        (folder/"builds.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")
        if checks_only:
            return
        with (folder/"pairs.csv").open("x",newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(COLUMNS)
            for args in plan(seed):
                row = pair(apps, *args)
                writer.writerow(row)
                if args[1:-1] == ("gcc","world",0,2,"base","base"):
                    stream.flush()
                    print("round", row[0], file=sys.stderr, flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("seed", type=int, choices=SEEDS)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (not args.check_only and os.sched_getaffinity(0)!={0}):
        parser.error("keep assertions, pin measurements to CPU 0")
    run(args.folder, args.seed, args.check_only)
