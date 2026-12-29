"""Measure four Nova variants and two C controls with the same native-loop harness."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from limited import ARMS, LEVELS, emit
import check_native
import loop_bench as bench
import assess
from native_loop import inputs, module, source, wrapper
from targeted import emit as targeted
from wallet_lab import build, CC, command, digest, RETRY
from records import save_csv, table

HOME = Path(__file__).resolve().parent
ALL = ("inplace", "value", *ARMS)
SEEDS = (29803, 29804)


def unit(task, files, block, name):
    if name in ALL[:3]:
        return source(task, files, block, name)
    text = module(task, files[block])
    if name == "targeted":
        code, plan = targeted(text, task)
    else:
        code, plan = emit(text, task, levels=LEVELS[name])
    assert set(plan) == {task} and set(plan[task]) == {"apply_event"}
    return code+"\n"+wrapper(task, True), plan


def checked(objects):
    earlier, expected, seen, original = {}, {}, set(), set()
    for line in (bench.HOME/"checked.jsonl").read_text().splitlines():
        b,t,n,cc,san,sha,plan,replies = json.loads(line)
        if n in ALL[:3]:
            assert (t,b,n,cc,san) not in original
            original.add((t,b,n,cc,san))
            assert earlier.setdefault((t,b,n), (sha,replies)) == (sha,replies)
    assert original == {(t,b,n,cc,s) for t,cc,b,n in bench.keys() if n in ALL[:3]
                        for s in ((False,True) if cc=="gcc" else (False,))}
    for line in (HOME/"verified.jsonl").read_text().splitlines():
        b,t,n,cc,san,sha,plan,replies = json.loads(line)
        k = t,cc,b,n
        assert (k,san) not in seen
        seen.add((k,san))
        assert bool(plan) == (n in ALL[3:])
        if n in ALL[:3]:
            assert (sha,replies) == earlier[t,b,n]
        if n in ARMS:
            obj = objects[k]
            assert obj["source"] == sha
            assert replies == [obj[x] for x in ("probe","short","wide")]
        assert expected.setdefault(k,sha) == sha
    assert seen == {(k,s) for k in bench.keys() for s in ((False,True) if k[1]=="gcc" else (False,))}
    return expected, objects


@contextmanager
def study(folder):
    from build_cost import checks
    objects = checks(folder)
    with patch.object(bench,"ARMS",ALL):
        expected, objects = checked(objects)
        index = {(cc, row["source"]):row for (t,cc,b,n),row in objects.items()}

        def compile_one(root,cc,name,raw):
            info = build(root,cc,name,raw)
            obj = digest((root/"solution.o").read_bytes())
            if name in ARMS:
                ref = index[cc,info["source"]]
                assert obj == ref["object"]
                assert all(info[k] == ref[k] for k in ("exports","public","text"))
            return dict(**info, object=obj)

        with patch.multiple(bench, source=unit, build=compile_one, check_sources=lambda:expected), \
             patch.multiple(assess, ARMS=ALL, SEEDS=SEEDS, check_sources=lambda:expected):
            yield objects


def measure(vectors, checks, out):
    if os.sched_getaffinity(0) != {0}:
        raise SystemExit("use taskset -c 0")
    out.mkdir()
    files = inputs()
    meta = dict(start=bench.stamp(), cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
                host=command(RETRY,"uname","-smr").strip(), affinity=sorted(os.sched_getaffinity(0)),
                revision=command(RETRY,"git","rev-parse","HEAD").strip(),
                tools={cc:command(RETRY,cc,"--version").splitlines()[0] for cc in CC})
    with study(checks), TemporaryDirectory() as work:
        fixtures = bench.fixture(vectors,Path(work))
        for seed in SEEDS:
            with TemporaryDirectory() as case:
                bench.series(out,files,fixtures,seed,Path(case))
    meta["end"] = bench.stamp()
    (out/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


def report(checks, runs, out):
    with study(checks) as refs:
        cells, comp, valid = assess.verify(runs)
        assert len(cells) == 960
        for seed in SEEDS:
            for r in table(runs/f"builds-{seed}.csv"):
                if r["name"] in ARMS:
                    ref = refs[r["task"],r["cc"],int(r["block"]),r["name"]]
                    assert r["object"] == ref["object"]
                    assert all(r[k] == str(ref[k]) for k in ("exports","public","text"))
        rows = list(assess.overview(cells,comp))
    decisions = classify(cells, valid)
    out.mkdir()
    save_csv(out/"cells.csv",cells)
    save_csv(out/"overview.csv",rows)
    save_csv(out/"performance.csv",decisions)
    return decisions


def classify(cells, valid):
    decisions = []
    for task in bench.TASKS:
        controls = [r for r in cells if r["task"] == task and r["name"] == "inplace"]
        sample = [r for r in cells if r["task"] == task]
        assert len(controls) == 48
        for name in ALL[3:]:
            group = [r for r in sample if r["name"] == name]
            assert len(group) == 96
            decisions.append(dict(task=task,name=name,
                                  controls=sum(not .95<=r["ratio"]<=1.05 for r in controls),
                                  rss=valid[task] and all(0<r["peak"]<=32768 for r in sample),
                                  above=sum(r["ratio"]>1.10 for r in group),
                                  orders=sum(max(r["AB"],r["BA"])>1.10 for r in group),
                                  above_half=sum(r["to_stock"]>.5 for r in group),
                                  oversize=sum(r["size"]>1.5 for r in group)))
    return decisions


if __name__ == "__main__":
    p = ArgumentParser()
    sub = p.add_subparsers(dest="action",required=True)
    check = sub.add_parser("check")
    check.add_argument("vectors",type=Path)
    for name,args in [("measure",["vectors","checks","out"]),("report",["checks","runs","out"])]:
        cmd = sub.add_parser(name)
        for arg in args:
            cmd.add_argument(arg,type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if opt.action == "check":
        with patch.multiple(check_native, ARMS=ALL, source=unit):
            check_native.check(inputs(),opt.vectors,range(6))
    elif opt.action == "measure":
        measure(opt.vectors,opt.checks,opt.out)
    else:
        report(opt.checks,opt.runs,opt.out)
        print((opt.out/"performance.csv").read_text(),end="")
