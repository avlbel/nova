"""Recompute the Zed comparison without invoking any toolchain."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
from statistics import median, quantiles

from series import BASE, COLUMNS, SEEDS, ROUNDS, PARTS, schedule, keys, old, save_csv, table


def verify(folder):
    expected=old()
    peak, samples, comp=defaultdict(int),defaultdict(list),defaultdict(list)
    memory={t:True for t in BASE}
    for seed in SEEDS:
        for key,row in zip(keys(),table(folder/f"builds-{seed}.csv"),strict=True):
            task,b,name=key
            assert (task,b,name,seed)==(row["task"],int(row["block"]),row["name"],int(row["seed"]))
            assert row["sha"]==expected[key]
            assert row["lib"]==(expected["lib"] if name=="zed" and task=="W" else "")
            assert 0<int(row["unit_ns"])<=int(row["build_ns"]) and int(row["bytes"])>0
            comp[task,name].append(row)
        for (key,part),row in zip(((k,p) for k in keys() for p in PARTS),
                                  table(folder/f"warm-{seed}.csv"),strict=True):
            assert (*key,part,seed)==(row["task"],int(row["block"]),row["name"],row["part"],int(row["seed"]))
            assert 0<int(row["ns"])<=int(row["wall"])
            memory[key[0]] &= int(row["kib"])>0
            peak[key]=max(peak[key],int(row["kib"]))
        for line,row in zip(schedule(seed),table(folder/f"pairs-{seed}.csv"),strict=True):
            assert list(row)==COLUMNS and list(row.values())[:8]==list(map(str,line))
            _,_,t,b,p,a,n,d=line
            an,bn,aw,bw,ar,br=map(int,list(row.values())[8:])
            assert 0<an<=aw and 0<bn<=bw and min(ar,br)>=0
            memory[t] &= min(ar,br)>0
            for name,r in ((a,ar),(n,br)):
                peak[t,b,name]=max(peak[t,b,name],r)
            samples[t,b,p,a,n,seed].append((an,bn,bw/aw,d))
    stats=[]
    for (t,b,p,a,n,seed),items in sorted(samples.items()):
        assert len(items)==ROUNDS
        ratio=[b_ns/a_ns for a_ns,b_ns,_,_ in items]
        lo,mid,hi=quantiles(ratio,method="inclusive")
        orders={}
        for d in ("AB","BA"):
            q=[v for v,r in zip(ratio,items) if r[3]==d]
            assert len(q)==ROUNDS//2
            orders[d]=median(q)
        stats.append(dict(task=t,block=b,part=p,base=a,name=n,seed=seed,q25=lo,ratio=mid,q75=hi,
                          **orders,a_ns=median(r[0] for r in items),b_ns=median(r[1] for r in items),
                          wall=median(r[2] for r in items),kib=peak[t,b,n]))
    return stats,comp,peak,memory


def report(stats,comp,peak,memory):
    tasks={}
    for t,bases in BASE.items():
        control=[r["ratio"] for r in stats if r["task"]==t and r["name"]==r["base"]]
        assert len(control)==24
        zed=[r for r in stats if r["task"]==t and r["name"]=="zed"]
        worst=max(r["ratio"] for r in zed)
        rss=max(r["kib"] for r in zed)
        qualified=min(control)>=.95 and max(control)<=1.05 and memory[t]
        tasks[t]=dict(control=[min(control),max(control)],valid_rss=memory[t],peak=rss,
                      qualified=qualified,admit=qualified and rss<=32768 and worst<=1.10)
        for a in bases:
            group=[r for r in zed if r["base"]==a]
            assert len(group)==24
            tasks[t][a]=dict(median=median(r["ratio"] for r in group),worst=max(r["ratio"] for r in group),
                             order=max(max(r["AB"],r["BA"]) for r in group),
                             input_ms={p:[median(r[f+"_ns"] for r in group if r["part"]==p)/1e6
                                          for f in "ab"] for p in PARTS})
        for n in (*bases,"zed"):
            builds=comp[t,n]
            assert len(builds)==12
            tasks[t]["build_"+n]=dict(ms=median(int(r["build_ns"]) for r in builds)/1e6,
                                      size=median(int(r["bytes"]) for r in builds),
                                      peak=max(peak[t,b,n] for b in range(6)))
    return tasks


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("target",type=Path)
    args=parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    data=verify(args.folder)
    result=report(*data)
    args.target.mkdir()
    save_csv(args.target/"cells.csv",data[0])
    text=json.dumps(result,indent=1,sort_keys=True)
    (args.target/"report.json").write_text(text+"\n")
    print(text)
