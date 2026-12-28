"""Audit adjacent pairs and report all cells including rejected controls."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median, quantiles

from paired import HERE, SEEDS, COLUMNS, ROUNDS, CCS, NOVA, FOREIGN, GRID, plan, targets, reps, expected


def read(folder,seed):
    meta = json.loads((folder/"builds.json").read_text())
    assert meta["seed"]==seed and meta["env"]["cpus"]==[0]
    builds = {}
    for key,b in zip(targets(),meta["builds"],strict=True):
        assert key==(b["cc"],b["mode"])
        assert b["checks"]==(1980 if b["mode"]=="zed" else 2380 if b["mode"] in FOREIGN else 2391)
        assert b["total_ns"]>=b["object_ns"]>=b["emit_ns"]>=0
        assert min(b["elf_bytes"],b["text_bytes"])>0
        builds[key]=b
    cells = defaultdict(list)
    with (folder/"pairs.csv").open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader)==COLUMNS
        for row,args in zip(reader,plan(seed),strict=True):
            i,cc,n,w,l,r,ba = args
            assert row[:8]==list(map(str,(i,cc,"queue",n,w,l,r,ba)))
            count,a,b,x,y,value = map(int,row[8:])
            assert value==expected("queue",n,42,w)
            assert min(count,a,b,x,y)>0 and count==reps(n,w,r)
            cells[cc,n,w,l,r].append((b/a,ba,a/count,b/count,x,y))
    return cells,builds


def summarize(rows):
    assert len(rows)==ROUNDS
    ratios,order,a,b,x,y = zip(*rows)
    assert sum(order)==ROUNDS//2
    q1,mid,q3 = quantiles(ratios,method="inclusive")
    ab,ba = [median(v[0] for v in rows if v[1]==direction) for direction in (0,1)]
    return dict(mid=mid,q1=q1,q3=q3,ab=ab,ba=ba,wins=sum(v<1 for v in ratios),
                ns_a=median(a),ns_b=median(b),peak_a=max(x),peak_b=max(y))


def controlled(data,key):
    cc,n,w,l,r = key
    if r in ("single","zed"):
        mode = "single"
    elif l=="c":
        mode = "c"
    else:
        mode = "local"
    return .95<=data[cc,n,w,mode,mode]["mid"]<=1.05


def span(values):
    if not values:
        return "—"
    return f"{min(values):.4f}…{max(values):.4f}"


def review(root,details=False):
    totals,costs = defaultdict(list),defaultdict(list)
    identities={}
    changes = Counter()
    count=bad=controls=peak=0
    for series,seed in zip(("first","repeat"),SEEDS,strict=True):
        cells,builds = read(root/series,seed)
        print(seed,len(cells),"cells",sum(b["checks"] for b in builds.values()),"checks")
        for key,b in builds.items():
            costs[key].append(b)
            if identities.setdefault(key,b["binary"])!=b["binary"]:
                changes[key]+=1
                assert key[1] in FOREIGN
        data = {k:summarize(rows) for k,rows in cells.items()}
        for key,v in data.items():
            cc,n,w,l,r = key
            v["trusted"] = controlled(data,key)
            count += ROUNDS
            peak = max(peak,v["peak_a"],v["peak_b"])
            if l==r:
                controls+=1
                bad+=int(not v["trusted"])
            group = ("edge" if w==65537 else "target" if n in (125000,500000) and w>=4096
                     else "short" if n<=8 else "common")
            totals[cc,group,l,r].append(v)
            if details:
                print(seed,*key,*(f"{x:.6f}" if isinstance(x,float) else x for x in v.values()))
        for cc in CCS:
            for m in ("birth","packed"):
                rows = [(n,w,data[cc,n,w,"local",m]) for n,w in GRID]
                assert len(rows)==17
                def passes(n,w,row):
                    limit = .95 if n in (125000,500000) and 4096<=w<=65536 else 1.05
                    orders = max(row["ab"],row["ba"]) if n>8 else 0
                    return row["trusted"] and row["mid"]<=limit and orders<=1.05
                print(seed,cc,m,"speed gates",sum(passes(*row) for row in rows),"/",len(rows),
                      "untrusted",sum(not row["trusted"] for _,_,row in rows))
    print("pairs",count,"peak",peak,"control outliers",bad,"/",controls,"differing",dict(changes))
    for key,rows in sorted(totals.items()):
        ok = [r for r in rows if r["trusted"]]
        values = [r["mid"] for r in ok]
        order = [r[k] for r in ok for k in ("ab","ba")]
        print(*key,len(ok),"/",len(rows),span(values),"orders",span(order),
              "<=.95",sum(x<=.95 for x in values),"<=1.10",sum(x<=1.10 for x in values))
    for key,rows in sorted(costs.items()):
        print(*key,"ELF",*(r["elf_bytes"] for r in rows),"text",*(r["text_bytes"] for r in rows),
              "ms",*(span([r[k]/1e6 for r in rows]) for k in ("emit_ns","object_ns","total_ns")))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=HERE)
    parser.add_argument("--details",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    review(args.root,args.details)
