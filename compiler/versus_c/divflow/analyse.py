"""Recompute the admission gates and sensitivity to execution order."""
import argparse
from collections import defaultdict, Counter
from statistics import median, quantiles

from pairs import HERE, SEEDS, FAST, replay, native


def limits(xs):
    return f"{min(xs):.5f}…{max(xs):.5f}"


def section(key):
    return "small" if key.startswith("short") else ("base" if key in FAST else "wide")


def screen(groups):
    counts, totals = Counter(), Counter()
    def gate(key, passed):
        counts[key] += int(passed)
        totals[key] += 1
    for (cc,t,key,left,right),entries in groups.items():
        def ratio(a,b):
            return median(row[0] for row in groups[cc,t,key,a,b])
        if (left,right)==("fallback","goose") and key in FAST:
            gate("goose",ratio(left,right)<=.95)
        if (left,right)!=("native","scale"):
            continue
        memory = max(row[1] for l in ("native","c","d78","scaled")
                     for row in groups[cc,t,key,l,"scale"])
        speed = ratio(left,right)
        if key.startswith("short"):
            gate(cc+"_short",speed<=1.10 and memory<=32768)
        else:
            best = max(ratio(m,right) for m in ("c","d78","scaled"))
            gate(cc+"_best",best<=1.10)
            gate(cc+"_long",best<=1.10 and speed<=.95 and memory<=32768)
    assert totals==Counter(goose=4,gcc_long=12,clang_long=12,gcc_short=10,clang_short=10,
                           gcc_best=12,clang_best=12)
    return {k:f"{counts[k]}/{n}" for k,n in sorted(totals.items())}


def report(directories, details=False):
    results = defaultdict(list)
    costs = defaultdict(list)
    by_key = defaultdict(list)
    candidate_peak = 0
    measurements, peak = 0,0
    for directory,seed in zip(directories,SEEDS,strict=True):
        groups = replay(directory,seed)
        print(seed,screen(groups))
        for (cc,t,key,left,right),entries in groups.items():
            ratios, memory, flips, a, b, control = zip(*entries)
            peak = max(peak,*memory,*control)
            measurements += len(ratios)
            q1,cent,q3 = quantiles(ratios,method="inclusive")
            if right=="scale":
                candidate_peak = max(candidate_peak,*memory)
            if (left,right)==("fallback","goose"):
                by_key[key].append(cent)
            by_flip = [median(r for r,_,flag,_,_,_ in entries if flag==i) for i in (0,1)]
            if details:
                print(seed,cc,t,key,left,right,
                      *(f"{v:.5f}" for v in (q1,cent,q3,*by_flip)),
                      f"{median(a)/1e6:.4f}",f"{median(b)/1e6:.4f}",max(memory))
            results[cc,left,right,section(key)].append((cent,*by_flip,median(a)/1e6,median(b)/1e6))
        for row in native.read(directory/"builds.csv"):
            costs[row["cc"],row["mode"]].append((int(row["size"]),int(row["ns"])/1e6,
                                                 int(row["child_ns"])/1e6))
    print("pairs",measurements,"peak KiB",peak,"scale",candidate_peak)
    for k,v in sorted(by_key.items()):
        print("goose/fallback",k,limits(v))
    for k,entries in sorted(results.items()):
        r,u,v,a,b=zip(*entries)
        print(*k,len(r),limits(r),"AB/BA",limits(u+v),"<=.95",sum(x<=.95 for x in r),
              "<=1.10",sum(x<=1.10 for x in r),"ms",limits(a+b))
    for k,entries in sorted(costs.items()):
        size,ns,cpu=zip(*entries)
        print(*k,"bytes",min(size),max(size),"ms",limits(ns),"children",limits(cpu))
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--details",action="store_true")
    args=parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    report((HERE/"first",HERE/"repeat"),args.details)
