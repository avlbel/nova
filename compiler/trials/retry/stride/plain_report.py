"""Replay both supplementary series, including original object and executable controls."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import permutations, product
import json
from pathlib import Path
import re
from statistics import median

from plain import HERE, augmented, refs
from plain_measure import ARMS, BASIC, COMPILE, NAME, PAIRS, SEEDS, keys, orders, schedule
from protocol import CC, table, save_csv, keys as prior_keys, SEEDS as prior_seeds
from report import environment, COST, PAIR


def prices(folder, db):
    groups = defaultdict(dict)
    for seed in COMPILE:
        positions, neighbours = Counter(), Counter()
        for row,line in zip(table(folder/f"times-{seed}.csv"),orders(seed),strict=True):
            assert list(row)==COST and list(row.values())[:8]==list(map(str,line))
            _,i,_,t,cc,b,n,j = line
            assert row["object"]==db[t,cc,b,n]["object"] and int(row["ns"])>0
            values = groups[seed,cc,b,i]
            assert n not in values and len(values)==j
            if j:
                neighbours[cc,b,next(reversed(values)),n] += 1
            values[n] = int(row["ns"])
            positions[cc,b,n,j] += 1
        assert positions == Counter(product(CC,range(6),ARMS[2:],range(4)))
        assert neighbours == Counter((cc,b,x,y) for cc,b in product(CC,range(6))
                                     for x,y in permutations(ARMS[2:],2))
    for seed,cc,b,n in product(COMPILE,CC,range(6),ARMS[2:]):
        square = [groups[seed,cc,b,i] for i in range(4)]
        assert all(len(q)==4 for q in square)
        yield dict(cc=cc,block=b,name=n,seed=seed,
                   ms=median(q[n] for q in square)/1e6,
                   to_stock=median(q[n]/q["stock"] for q in square),
                   to_guard=median(q[n]/q["carry_fast"] for q in square),
                   size=db["batch",cc,b,n]["text"]/db["batch",cc,b,"stock"]["text"])


def runtime(folder, db):
    pairs, peaks = defaultdict(list), defaultdict(list)
    binaries = {}
    for previous in prior_seeds:
        for row,k in zip(table(HERE/"timings"/f"builds-{previous}.csv"),prior_keys(),strict=True):
            assert k==(row["task"],row["cc"],int(row["block"]),row["name"])
            assert int(row["seed"])==previous
            item = row["sha"],row["bytes"]
            assert binaries.setdefault(k,item)==item
    for seed in SEEDS:
        for r,k in zip(table(folder/f"builds-{seed}.csv"),keys(),strict=True):
            assert k==(r["task"],r["cc"],int(r["block"]),r["name"]) and seed==int(r["seed"])
            item = r["sha"],r["bytes"]
            assert re.fullmatch("[0-9a-f]{64}",r["sha"]) and binaries.setdefault(k,item)==item
            assert all(int(r[key])>0 for key in ("bytes","unit_ns","emit_ns"))
            assert all(r[f]==str(db[k][f]) for f in ("object","text","public","exports","source"))
        for r,(k,p) in zip(table(folder/f"warm-{seed}.csv"),product(keys(),("short","wide")),strict=True):
            assert (*k,p,seed)==(r["task"],r["cc"],int(r["block"]),r["name"],r["part"],int(r["seed"]))
            assert 0<int(r["ns"])<=int(r["wall"]) and int(r["kib"])>=0
            peaks[seed,k,p].append(int(r["kib"]))
        for r,line in zip(table(folder/f"pairs-{seed}.csv"),schedule(seed),strict=True):
            assert list(r)==PAIR and list(r.values())[:9]==list(map(str,line))
            _,_,t,cc,b,p,a,n,d = line
            for side,arm in (("a",a),("b",n)):
                assert 0<int(r[side+"_ns"])<=int(r[side+"_wall"]) and int(r[side+"_kib"])>=0
                peaks[seed,(t,cc,b,arm),p].append(int(r[side+"_kib"]))
            pairs[seed,cc,b,p,a,n,d].append(int(r["b_ns"])/int(r["a_ns"]))
    assert len(pairs)==480
    for seed,cc,b,p,(a,n) in product(SEEDS,CC,range(6),("short","wide"),PAIRS):
        ab,ba = (pairs[seed,cc,b,p,a,n,d] for d in ("AB","BA"))
        assert len(ab)==len(ba)==12
        used = peaks[seed,("batch",cc,b,a),p]+peaks[seed,("batch",cc,b,n),p]
        yield dict(seed=seed,cc=cc,block=b,part=p,base=a,name=n,ratio=median(ab+ba),
                   AB=median(ab),BA=median(ba),peak=max(used),missing=min(used)==0)


def status(price, rows):
    controls = [r["ratio"] for r in rows if r["base"]==r["name"]]
    relevant = [r for r in price if r["name"]==NAME]
    assert len(controls)==48 and len(relevant)==24
    assert Counter((r["base"],r["name"]) for r in rows)==Counter({pair:48 for pair in PAIRS})
    return dict(controls=sum(not .95<=x<=1.05 for x in controls),low=min(controls),high=max(controls),
                build=all(r["to_stock"]<=2 for r in relevant),size=all(r["size"]<=1.50 for r in relevant),
                peak=max(r["peak"] for r in rows),rss=all(r["peak"]<=32768 and not r["missing"] for r in rows),
                both_c=all(r["ratio"]<=1.10 for r in rows if r["name"]==NAME and r["base"] in BASIC[:2]),
                regression=sum(r["ratio"]>1.05 and r["base"]=="carry_fast" for r in rows))


def process(checks,runs,timings,out):
    assert environment(runs)==environment(timings)==environment(HERE/"timings")
    db = refs(checks,augmented())
    price = list(prices(runs,db))
    rows = list(runtime(timings,db))
    verdict = status(price,rows)
    summary = []
    for cc,(a,n) in product(CC,PAIRS):
        cells = [r for r in rows if (r["cc"],r["base"],r["name"])==(cc,a,n)]
        assert len(cells)==24
        summary.append(dict(cc=cc,base=a,name=n,mid=median(r["ratio"] for r in cells),
                            low=min(r["ratio"] for r in cells),high=max(r["ratio"] for r in cells),
                            above=sum(r["ratio"]>1.10 for r in cells),
                            AB=max(r["AB"] for r in cells),BA=max(r["BA"] for r in cells)))
    out.mkdir()
    save_csv(out/"costs.csv",price)
    save_csv(out/"cells.csv",rows)
    save_csv(out/"summary.csv",summary)
    (out/"result.json").write_text(json.dumps(verdict,sort_keys=True,indent=1)+"\n")
    return verdict


if __name__=="__main__":
    parser = ArgumentParser()
    for arg in ("checks","runs","timings","out"):
        parser.add_argument(arg,type=Path)
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    print(json.dumps(process(opt.checks,opt.runs,opt.timings,opt.out),sort_keys=True))
