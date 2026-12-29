"""Reproduce the native-loop tables and the decision per workload."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from loop_bench import ARMS, CC, PARTS, SEEDS, TASKS, check_sources, keys, schedule, save_csv
from records import table
from analyze import summarize


def verify(folder):
    expected=check_sources()
    elf, exports={},{}
    stats=defaultdict(list)
    comp=defaultdict(list)
    text,peak={},defaultdict(int)
    valid={t:True for t in TASKS}
    for seed in SEEDS:
        for k,r in zip(keys(),table(folder/f"builds-{seed}.csv"),strict=True):
            t,cc,b,n=k
            assert k==(r["task"],r["cc"],int(r["block"]),r["name"]) and seed==int(r["seed"])
            assert r["source"]==expected[k] and r["sha"]==elf.setdefault(k,r["sha"])
            assert int(r["public"])==(1 if n in ARMS[:2] else 26)
            assert exports.setdefault((t,n in ARMS[:2]),r["exports"])==r["exports"]
            assert text.setdefault(k,int(r["text"]))==int(r["text"])>0
            comp[t,cc,n].append(r)
        for (k,p),r in zip(((k,p) for k in keys() for p in PARTS),
                           table(folder/f"warm-{seed}.csv"),strict=True):
            assert (*k,p,seed)==(r["task"],r["cc"],int(r["block"]),r["name"],r["part"],int(r["seed"]))
            assert 0<int(r["ns"])<=int(r["wall"])
            valid[k[0]] &= int(r["kib"])>0
            peak[k]=max(peak[k],int(r["kib"]))
        for line,r in zip(schedule(seed),table(folder/f"pairs-{seed}.csv"),strict=True):
            assert list(r.values())[:9]==list(map(str,line))
            _,_,t,cc,b,p,a,n,d=line
            an,bn,aw,bw,ar,br=map(int,list(r.values())[9:])
            assert 0<an<=aw and 0<bn<=bw and min(ar,br)>=0
            valid[t] &= min(ar,br)>0
            for name,rss in ((a,ar),(n,br)):
                peak[t,cc,b,name]=max(peak[t,cc,b,name],rss)
            stats[t,cc,b,p,a,n,seed].append((bn/an,d,an,bn))
    groups={k:summarize(rows) for k,rows in stats.items()}
    cells=[]
    for (t,cc,b,p,a,n,seed),row in sorted(groups.items()):
        stock=groups[t,cc,b,p,a,"stock",seed]["ratio"]
        cells.append(dict(task=t,cc=cc,block=b,part=p,base=a,name=n,seed=seed,**row,
                          to_stock=row["ratio"]/stock,peak=peak[t,cc,b,n],
                          size=text[t,cc,b,n]/text[t,cc,b,"stock"]))
    return cells,comp,valid


def overview(cells,comp):
    for (t,cc,n),build in sorted(comp.items()):
        assert len(build)==12
        group=[r for r in cells if (r["task"],r["cc"],r["name"])==(t,cc,n)]
        a=[r for r in group if r["base"]==ARMS[0]]
        b=[r["ratio"] for r in group if r["base"]==ARMS[1]]
        def ms(data,k):
            return median(int(r[k]) for r in data)/1e6
        yield dict(task=t,cc=cc,name=n,mid=median(r["ratio"] for r in a),worst=max(r["ratio"] for r in a),
                   second=max(b) if b else "",orders=max(max(r["AB"],r["BA"]) for r in group),
                   to_stock=max(r["to_stock"] for r in group),peak=max(r["peak"] for r in group),
                   size=max(r["size"] for r in group),text=median(int(r["text"]) for r in build),
                   elf=median(int(r["bytes"]) for r in build),unit_ms=ms(build,"unit_ns"),
                   emit_ms=ms(build,"emit_ns"),cost=ms(build,"unit_ns")/ms(comp[t,cc,"stock"],"unit_ns"))


def verdict(cells,rows,valid):
    result={}
    for t in TASKS:
        controls=[r["ratio"] for r in cells if r["task"]==t and r["base"]==r["name"]]
        owners=[r for r in rows if r["task"]==t and r["name"]=="owner"]
        assert len(controls)==48 and len(owners)==len(CC)
        result[t]=dict(self=min(controls)>=.95 and max(controls)<=1.05,
                       rss=valid[t] and max(r["peak"] for r in rows if r["task"]==t)<=32768,
                       bases=all(max(r["worst"],r["second"])<=1.10 for r in owners),
                       half=all(r["to_stock"]<=.5 for r in owners),
                       size=all(r["size"]<=1.5 for r in owners),
                       build=all(r["cost"]<=2 for r in owners))
    return dict(tasks=result,candidate=all(all(v.values()) for v in result.values()))


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    cells,comp,valid=verify(args.folder)
    rows=list(overview(cells,comp))
    args.out.mkdir()
    save_csv(args.out/"cells.csv",cells)
    save_csv(args.out/"overview.csv",rows)
    doc=json.dumps(verdict(cells,rows,valid),indent=1)
    (args.out/"result.json").write_text(doc+"\n")
    print(doc)
