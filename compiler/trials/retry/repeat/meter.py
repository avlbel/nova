"""Rebuild all 144 release binaries and match both archived series before timing."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
from fractions import Fraction
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/"bound"
sys.path.insert(0,str(OLD))
import bound_meter as b
import bound_score as score

bench = b.m.bench
tail = score.tail
COMPILE = 30105,30106
SEEDS = 30103,30104
PILOT = 30101,30102
COUNT = 96
FIELDS = ("source","object","exports","public","text","sha","bytes")


def schedule(seed):
    with b.study(), patch.object(b.m,"COUNT",COUNT):
        yield from b.m.schedule(seed)


def controls(seed):
    rng = Random(seed)
    groups = [(t,cc,k,p,n,n) for t,cc,k,n in b.keys() if n in score.C for p in bench.PARTS]
    orders = {}
    for key in groups:
        orders[key] = ["AB","BA"]*(COUNT//2)
        rng.shuffle(orders[key])
    for i in range(COUNT):
        rng.shuffle(groups)
        for key in groups:
            yield seed,i,*key,orders[key][i]


def binaries(folder,seeds):
    stamps = {}
    for seed in seeds:
        for key,row in zip(b.keys(),b.table(folder/f"builds-{seed}.csv"),strict=True):
            tail.check_row(row,tail.BUILD,(*key,seed))
            value = {k:row[k] for k in FIELDS}
            assert stamps.setdefault(key,value)==value,(seed,key)
    return stamps


def match(key,data,stamps):
    for k in FIELDS:
        assert str(data[k])==stamps[key][k],(key,k,data[k],stamps[key][k])


def fixtures_checked(vectors,root,refs):
    with patch.object(bench,"TASKS",b.tasks):
        fixtures = bench.fixture(vectors,root)
    fingerprints = (OLD.parent/"loops/fingerprints.txt").read_text().splitlines()
    assert len(fixtures)==24 and len(fingerprints)==18
    for (t,block,p),(path,answer) in fixtures.items():
        raw,expected = b.m.p.vector(t,vectors,p,block)
        assert bench.N==3 and raw==path.read_bytes() and answer==expected*bench.N
        if t=="generate":
            key = f"{p} {block} {len(raw)} {bench.digest(raw)} {len(expected)} {bench.digest(expected)} "
            assert sum(row.startswith(key) for row in fingerprints)==1
        index = ("probe","short","wide").index(p)
        for cc in b.CC:
            for n in b.ARMS:
                assert bench.digest(expected)==refs[t,cc,block,n]["replies"][index]
    return fixtures


def compile_all(folder,root,seed,files,stamps):
    exes,builds = {},[]
    for key in b.keys():
        t,cc,k,n = key
        start = monotonic_ns()
        unit,_ = b.source(t,files,k,n)
        elapsed = monotonic_ns()-start
        assert unit.endswith(bench.wrapper(t,n not in score.C))
        data = b.m.p.compile_one(root,cc,n,unit)
        match(key,data,stamps)
        exe = exes[key] = root/f"{t}-{cc}-{k}-{n}"
        (root/"exec").rename(exe)
        assert bench.digest(exe.read_bytes())==data["sha"]
        builds.append(dict(task=t,cc=cc,block=k,name=n,seed=seed,emit_ns=elapsed,**data))
    b.save_csv(folder/f"builds-{seed}.csv",builds)
    return exes


def warm(folder,seed,tool,exes,fixtures):
    rows = []
    for (t,cc,k,n),exe in exes.items():
        for p in bench.PARTS:
            ns,wall,kib = bench.sample(tool,exe,fixtures[t,k,p])
            rows.append(dict(task=t,cc=cc,block=k,name=n,part=p,seed=seed,ns=ns,wall=wall,kib=kib))
    b.save_csv(folder/f"warm-{seed}.csv",rows)


def pairs(folder,seed,tool,exes,fixtures,plan):
    with (folder/f"pairs-{seed}.csv").open("x",newline="") as stream:
        writer = csv.writer(stream,lineterminator="\n")
        writer.writerow(tail.PAIR)
        previous = -1
        for line in plan(seed):
            _,i,t,cc,k,p,a,n,order = line
            if previous!=i:
                stream.flush()
                previous=i
                print(bench.stamp(),seed,"round",i+1,flush=True)
            keys = {"A":a,"B":n}
            pair = {s:bench.sample(tool,exes[t,cc,k,keys[s]],fixtures[t,k,p]) for s in order}
            writer.writerow([*line,*(v for values in zip(pair["A"],pair["B"]) for v in values)])


def preliminary(folder,seed):
    rss,ratios = defaultdict(list),defaultdict(list)
    keys = [(*key,p) for key in b.keys() for p in bench.PARTS]
    for key,row in zip(keys,b.table(folder/f"warm-{seed}.csv"),strict=True):
        tail.check_row(row,tail.WARM,(*key,seed))
        tail.measurement(row,"",rss[key])
    for line,row in zip(controls(seed),b.table(folder/f"pairs-{seed}.csv"),strict=True):
        tail.check_row(row,tail.PAIR,line)
        _,i,t,cc,k,p,a,n,d = line
        key = (t,cc,k,a,p)
        assert a==n and a in score.C and key in rss
        x,y = (tail.measurement(row,prefix,rss[key]) for prefix in ("a_","b_"))
        ratios[key,d].append(Fraction(y,x))
    summary = []
    for key in keys:
        t,cc,k,n,p = key
        memory = rss[key]
        if n not in score.C:
            assert len(memory)==1
            continue
        ab,ba = ratios[key,"AB"],ratios[key,"BA"]
        assert len(ab)==len(ba)==COUNT//2 and len(memory)==1+2*COUNT
        ratio = median(ab+ba)
        summary.append(dict(seed=seed,task=t,cc=cc,block=k,name=n,part=p,
                            ratio=float(ratio),AB=float(median(ab)),BA=float(median(ba)),
                            ok=tail.LOW<=ratio<=tail.HIGH,peak=max(memory),missing=memory.count(0)))
    assert len(summary)==96 and len(ratios)==192
    peak = max(map(max,rss.values()))
    missing = sum(v.count(0) for v in rss.values())
    verdict = dict(controls=sum(not r["ok"] for r in summary),peak=peak,missing=missing)
    return summary,verdict


def measure(dest,vectors):
    assert COUNT==96 and SEEDS==(30103,30104) and PILOT==(30101,30102) and COMPILE==(30105,30106)
    assert os.sched_getaffinity(0)=={0}
    refs = b.reference(HERE/"checks")
    stamps = binaries(OLD/"timings",b.SEEDS)
    for k,r in refs.items():
        assert all(str(r[f])==stamps[k][f] for f in b.m.FIELDS)
    env = b.m.p.build_cost.environment()
    baseline = json.loads((OLD/"timings/env.json").read_text())
    assert all(env[k]==baseline[k] for k in env if k!="revision")
    dest.mkdir()
    cost,pilot,run = (dest/n for n in ("runs","pilot","timings"))
    for d in cost,pilot,run:
        d.mkdir()
    start = bench.stamp()
    with b.study(), patch.object(b.m,"COMPILE",COMPILE):
        b.m.costs(cost,refs)
    save_meta(cost,dict(env,start=start,end=bench.stamp()))
    start,events = bench.stamp(),[]
    with TemporaryDirectory() as work:
        fixtures = fixtures_checked(vectors,Path(work),refs)
        files = b.m.p.speed.inputs()
        for seed,check in zip(SEEDS,PILOT):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                tool = bench.meter(root)
                exes = compile_all(run,root,seed,files,stamps)
                built = bench.stamp()
                warm(pilot,check,tool,exes,fixtures)
                pairs(pilot,check,tool,exes,fixtures,controls)
                _,verdict = preliminary(pilot,check)
                print(check,verdict,flush=True)
                event = dict(seed=seed,pilot=check,built=built,measured=bench.stamp(),**verdict)
                (pilot/f"before-{check}.json").write_text(json.dumps(event,sort_keys=True)+"\n")
                warm(run,seed,tool,exes,fixtures)
                pairs(run,seed,tool,exes,fixtures,schedule)
                events.append(dict(event,finished=bench.stamp()))
    save_meta(run,dict(env,start=start,end=bench.stamp(),events=events))


def save_meta(folder,data):
    (folder/"env.json").write_text(json.dumps(data,sort_keys=True,indent=1)+"\n")


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("vectors",type=Path)
    p.add_argument("dest",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    measure(args.dest,args.vectors)
