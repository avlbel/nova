"""Replay all A/A observations. The child's CPU time is not a kernel-only clock."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import diagnose as d
from diagnose import b, tail, bench, HERE, SEEDS

CLOCKS = ("inner","wall","cpu")


def read(row,prefix):
    ns,wall,kib,user,kernel,vol,forced = d.validate([int(row[prefix+k]) for k in d.MEASURES])
    return dict(inner=ns,wall=wall,cpu=(user+kernel)*1000,kib=kib,vol=vol,forced=forced)


def p90(values):
    return sorted(values)[(len(values)*9-1)//10]


def distribution(pairs,clock):
    ratios = [Fraction(y[clock],x[clock]) for _,x,y in pairs]
    spread = [max(ratio,1/ratio) for ratio in ratios]
    return median(spread),p90(spread),ratios


def group(pairs):
    assert len(pairs)==96 and Counter(p[0] for p in pairs)==dict(AB=48,BA=48)
    fields = {}
    for clock in CLOCKS:
        mid,high,ratios = distribution(pairs,clock)
        value = median(ratios)
        fields[clock] = float(value)
        fields[clock+"_ok"] = tail.LOW<=value<=tail.HIGH
        for direction in ("AB","BA"):
            fields[clock+"_"+direction] = float(median(r for r,(o,_,_) in zip(ratios,pairs,strict=True)
                                                     if o==direction))
        fields[clock+"_mid"] = float(mid)
        fields[clock+"_p90"] = float(high)
    return fields


def stats(pairs):
    obs = [item for _,x,y in pairs for item in (x,y)]
    result = dict(pairs=len(pairs),peak=max(o["kib"] for o in obs),missing=sum(not o["kib"] for o in obs))
    for k in ("vol","forced"):
        v = [o[k] for o in obs]
        result.update({k+"_n":sum(x>0 for x in v), k+"_mid":median(v), k+"_p90":p90(v)})
    for clock in CLOCKS:
        mid,high,_ = distribution(pairs,clock)
        result[clock+"_mid"] = mid
        result[clock+"_p90"] = high
    return result


def reduced(wall,cpu):
    return 2*(cpu-1)<=wall-1


def process(folder,out):
    assert tail.environment(folder)==tail.environment(d.r.HERE/"data/timings")
    env = json.loads((folder/"env.json").read_text())
    assert env["meter"]==bench.digest(d.meter_source())
    assert env["c_flags"]==["-std=c11","-O3","-march=native"]
    at = datetime.fromisoformat(env["start"])
    stamps = d.stamps()
    rows,summary,series,switches = [],[],[],[]
    rss = []
    for seed,event in zip(SEEDS,env["events"],strict=True):
        built,warm,end = (datetime.fromisoformat(event[k]) for k in ("built","warmed","finished"))
        assert event["seed"]==seed and at<built<warm<end
        at = end
        for key,row in zip(d.keys(),b.table(folder/f"builds-{seed}.csv"),strict=True):
            tail.check_row(row,tail.BUILD,(*key,seed))
            d.r.match(key,row,stamps)
            assert int(row["unit_ns"])>0 and int(row["emit_ns"])>0
        keys = [(*key,p) for key in d.keys() for p in bench.PARTS]
        for key,row in zip(keys,b.table(folder/f"warm-{seed}.csv"),strict=True):
            tail.check_row(row,d.WARM,(*key,seed))
            rss.append(read(row,"")["kib"])
        groups = defaultdict(list)
        for line,row in zip(d.schedule(seed),b.table(folder/f"pairs-{seed}.csv"),strict=True):
            tail.check_row(row,d.PAIR,line)
            _,i,t,cc,k,p,a,n,direction = line
            assert a==n
            x,y = read(row,"a_"),read(row,"b_")
            rss.extend((x["kib"],y["kib"]))
            pairs = groups[t,cc,k,n,p]
            assert len(pairs)==i
            pairs.append((direction,x,y))
        assert set(groups)==set(keys)
        for (t,cc,k,n,p),pairs in groups.items():
            rows.append(dict(seed=seed,task=t,cc=cc,block=k,name=n,part=p,**group(pairs)))
        for task,name in product(b.tasks,d.r.score.C):
            pairs = [p for (t,_,_,n,_),g in groups.items() if (t,n)==(task,name) for p in g]
            assert len(pairs)==768
            data = stats(pairs)
            passed = reduced(data["wall_mid"],data["cpu_mid"])
            summary.append(dict(seed=seed,task=task,name=name,**data,reduced=passed))
        total = [p for g in groups.values() for p in g]
        series.append(dict(seed=seed,**stats(total)))
        for forced in (False,True):
            subset = [p for p in total if bool(p[1]["forced"]+p[2]["forced"])==forced]
            switches.append(dict(seed=seed,forced=forced,**(stats(subset) if subset else dict(pairs=0))))
    assert at<=datetime.fromisoformat(env["end"])
    assert len(rss)==12352 and len(rows)==64 and len(summary)==8
    good = 0<min(rss) and max(rss)<=32768
    decision = dict(peak=max(rss),missing=rss.count(0),reduced=sum(r["reduced"] for r in summary),
                    supported=good and all(r["reduced"] for r in summary),
                    outside={k:sum(not r[k+"_ok"] for r in rows) for k in CLOCKS})
    out.mkdir()
    for name,data in (("cells",rows),("summary",summary),("series",series),("switches",switches)):
        columns = list(dict.fromkeys(k for row in data for k in row))
        def number(x):
            return float(x) if isinstance(x,Fraction) else x
        b.save_csv(out/(name+".csv"),[{k:number(r.get(k,"")) for k in columns} for r in data])
    (out/"decision.json").write_text(json.dumps(decision,sort_keys=True,indent=1)+"\n")
    return decision


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("--data",type=Path,default=HERE/"runs")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        out = args.out or Path(work)/"recomputed"
        print(process(args.data,out))
        if not args.out:
            snapshot = lambda p:{f.name:f.read_bytes() for f in p.iterdir()}
            assert snapshot(HERE/"score")==snapshot(out)
