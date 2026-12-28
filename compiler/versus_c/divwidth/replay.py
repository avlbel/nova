"""Recompute the original decisions from complete, ordered pair files."""
from collections import Counter, defaultdict
import argparse
import csv
import json
from pathlib import Path
from statistics import median, quantiles

from build import HERE, targets, MODES, REFS
from inputs import expected, WRAP
from measure import plan, reps, SEEDS, COLUMNS, ROUNDS


def replay(folder, seed):
    data = json.loads((folder/"builds.json").read_text())
    assert data["seed"]==seed and data["env"]["cpus"]==[0]
    builds = data["builds"]
    assert [(b["cc"],b["task"],b["mode"]) for b in builds]==list(targets())
    for b in builds:
        assert b["checks"] == (1980 if b["mode"]=="zed" else 2380+(b["mode"] in MODES))
        assert b["total_ns"]>=b["object_ns"]>=b["emit_ns"]>=0
        assert b["elf_bytes"]>0 and b["text_bytes"]>0
    groups = defaultdict(list)
    with (folder/"pairs.csv").open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader)==COLUMNS
        for record, args in zip(reader, plan(seed), strict=True):
            i, cc, t, n, w, left, right, ba = args
            assert record[:8]==list(map(str,args)), (args,record)
            count,a,b,x,y,value = map(int,record[8:])
            assert value==expected(t,n,42,w) and min(a,b,x,y,count)>0
            assert count==reps(t,n,w,right)
            groups[args[1:-1]].append((b/a,ba,a/count,b/count,x,y))
    return groups, builds


def summarize(rows):
    ratios, order, a, b, x, y = zip(*rows)
    assert len(rows)==ROUNDS and sum(order)==ROUNDS//2
    q1,mid,q3 = quantiles(ratios, method="inclusive")
    ab,ba = [median(r[0] for r in rows if r[1]==flag) for flag in (0,1)]
    return dict(mid=mid, q1=q1, q3=q3, ab=ab, ba=ba, wins=sum(r<1 for r in ratios),
                ns_a=median(a), ns_b=median(b), peak_a=max(x), peak_b=max(y))


def interval(x):
    return f"{min(x):.5f}…{max(x):.5f}"


def review(folders, details=False):
    totals, costs = defaultdict(list), defaultdict(list)
    hashes, builds_seen = {}, Counter()
    count = 0
    for seed, folder in zip(SEEDS, folders, strict=True):
        groups, builds = replay(folder, seed)
        count += len(groups)*ROUNDS
        for b in builds:
            key = b["cc"],b["task"],b["mode"]
            if hashes.setdefault(key, b["binary"])!=b["binary"]:
                builds_seen[b["mode"]] += 1
                assert b["mode"] not in (*MODES,*REFS)
            costs[b["cc"],b["mode"]].append(b)
        print(seed,len(groups),"cells",sum(b["checks"] for b in builds),"checks")
        summary = {k:summarize(v) for k,v in groups.items()}
        for key,row in summary.items():
            cc,t,n,w,l,r = key
            ref = "base" if l in MODES else "c"
            family = WRAP.get(t,t) if ref=="c" else t
            controls = [summary[cc,family,n,w,ref,ref]["mid"]]
            if l in REFS and r in MODES:
                controls.append(summary[cc,t,n,w,"base","base"]["mid"])
            trusted = all(.95<=v<=1.05 for v in controls)
            row["trusted"] = trusted
            kind = "long" if n>=4096 else "short"
            totals[cc,t,kind,l,r].append(row)
            if details:
                print(seed,*key,*(f"{v:.6f}" if isinstance(v,float) else v for v in row.values()))
        for mode in MODES[1:]:
            for cc in ("gcc","clang"):
                cells = {(t,n,w):v for (k,t,n,w,l,r),v in summary.items()
                         if k==cc and t in WRAP and l=="base" and r==mode}
                long = [v for (t,n,w),v in cells.items() if n>=4096]
                short = [v for (t,n,w),v in cells.items() if n<4096]
                assert len(long)==30 and len(short)==63
                def passed(rows,limit):
                    return sum(v["trusted"] and v["mid"]<=limit for v in rows)
                print(seed,cc,mode,"long",passed(long,.95),"short",passed(short,1.05),
                      "untrusted",sum(not v["trusted"] for v in cells.values()))
    print("pairs",count,"differing binaries",dict(builds_seen))
    for key,rows in sorted(totals.items()):
        mids = [v["mid"] for v in rows]
        order = [v[k] for v in rows for k in ("ab","ba")]
        print(*key,len(rows),interval(mids),"orders",interval(order),
              "KiB",max(v["peak_b"] for v in rows),"untrusted",sum(not v["trusted"] for v in rows),
              "<=.95",sum(x<=.95 for x in mids),"<=1.10",sum(x<=1.10 for x in mids))
    for key,rows in sorted(costs.items()):
        print(*key,"ELF",min(v["elf_bytes"] for v in rows),max(v["elf_bytes"] for v in rows),
              "ms",*(interval([v[k]/1e6 for v in rows]) for k in ("emit_ns","object_ns","total_ns")))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--root", type=Path, default=HERE)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    review([args.root/name for name in ("first","repeat")],args.details)
