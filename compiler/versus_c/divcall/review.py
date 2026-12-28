"""Audit call-level timings and reproduce the boundaries in machine code."""
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory

from measure import (HERE, VARIANTS, SEEDS, FAST, native, replay, gate, compile_one, name)
from inspect_flow import outline


def interval(xs):
    return f"{min(xs):.5f}…{max(xs):.5f}"


def review(details=False, rebuild=False):
    totals, costs = defaultdict(list), defaultdict(list)
    binaries = {}
    count = peak = 0
    for series,seed in zip(("first","repeat"),SEEDS,strict=True):
        folder=HERE/series
        groups=replay(folder,seed)
        print(seed,gate(groups))
        for (cc,t,k,l,r),values in groups.items():
            ratios,flips,p,q,a,b = zip(*values)
            count += len(values)
            peak = max(peak,*p,*q)
            mid = median(ratios)
            directions = [median(v[0] for v in values if v[1]==i) for i in (0,1)]
            area = "small" if k.startswith("short") else ("common" if k in FAST else "wide")
            totals[cc,l,r,area].append((mid,*directions,max(q)))
            if details:
                q1,_,q3=quantiles(ratios,method="inclusive")
                print(seed,cc,t,k,l,r,*(f"{v:.5f}" for v in (q1,mid,q3,*directions)),
                      max(q),median(a),median(b))
        for row in native.read(folder/"builds.csv"):
            cc,t,m = row["cc"],row["task"],row["mode"]
            costs[cc,m].append(tuple(int(row[k]) for k in ("size","emit_ns","objects_ns","ns","child_ns")))
            if m in VARIANTS:
                tag = cc,t,m
                assert binaries.setdefault(tag,row["binary"])==row["binary"]
    print("pairs",count,"peak",peak)
    for k,g in sorted(totals.items()):
        r,u,v,q=zip(*g)
        print(*k,len(r),interval(r),"AB/BA",interval(u+v),"KiB",max(q),
              "<=.95",sum(x<=.95 for x in r),"<=1.10",sum(x<=1.10 for x in r))
    for k,g in sorted(costs.items()):
        size,*rest = zip(*g)
        print(*k,"bytes",min(size),max(size),"ms",*[interval([n/1e6 for n in values]) for values in rest])
    if rebuild:
        with TemporaryDirectory() as work:
            for (cc,t,m),h in binaries.items():
                tag = name(cc,t,m)
                folder = Path(work)/tag
                row = compile_one(folder,cc,t,m,False)
                assert h==row["binary"], tag
                sym = "fn_"+("edge" if t=="E" else "run")+"0"
                print("loop",tag,outline(folder/"app",sym))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--details",action="store_true")
    parser.add_argument("--rebuild",action="store_true")
    args=parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    review(args.details,args.rebuild)
