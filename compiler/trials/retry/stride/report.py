"""Validate the full compiler and execution schedules before computing any gates."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime
from itertools import permutations, product
import json
from pathlib import Path
import re
from statistics import median, quantiles

from protocol import ARMS, CC, COMPILE, SEEDS, keys, schedule, orders, reference, known, table, save_csv

C = ARMS[:2]
NOVA = ARMS[2:]
FAST = NOVA[3:]
BLOCKS = range(6)
PARTS = ("short", "wide")
COST = "seed round group task cc block name position ns object".split()
PAIR = "seed round task cc block part a b order a_ns b_ns a_wall b_wall a_kib b_kib".split()


def environment(folder):
    meta = json.loads((folder/"env.json").read_text())
    assert meta["affinity"] == [0] and meta["cpu"] and all(meta["tools"][cc] for cc in CC)
    assert datetime.fromisoformat(meta["start"]) < datetime.fromisoformat(meta["end"])
    return tuple(meta[k] for k in ('cpu','tools','platform','python','flags'))


def costs(runs, refs):
    groups = defaultdict(dict)
    for seed in COMPILE:
        positions, neighbours = Counter(), Counter()
        for row, expected in zip(table(runs/f"times-{seed}.csv"), orders(seed), strict=True):
            assert list(row) == COST and list(row.values())[:8] == list(map(str, expected))
            _, r, _, t, cc, b, name, j = expected
            assert row["object"] == refs[t,cc,b,name]["object"] and int(row["ns"]) > 0
            block = groups[cc,b,seed,r]
            assert name not in block
            assert len(block) == j
            if j:
                neighbours[cc,b,next(reversed(block)),name] += 1
            block[name] = int(row["ns"])
            positions[cc,b,name,j] += 1
        assert positions == Counter(product(CC,BLOCKS,NOVA,range(6)))
        assert neighbours == Counter((cc,b,x,y) for cc,b in product(CC,BLOCKS) for x,y in permutations(NOVA,2))
    assert len(groups) == 144 and all(set(g)==set(NOVA) for g in groups.values())
    rows, summary = [], []
    for cc,b,seed in product(CC,BLOCKS,COMPILE):
        six = [g for k,g in groups.items() if k[:3]==(cc,b,seed)]
        assert len(six) == 6
        for name in NOVA:
            text = refs["batch",cc,b,name]["text"]
            parent = name.removesuffix("_fast")
            rows.append(dict(cc=cc,block=b,seed=seed,name=name,ns=median(g[name] for g in six),
                             ratio=median(g[name]/g["stock"] for g in six),
                             paired=median(g[name]/g[parent] for g in six) if name in FAST else "",
                             text=text,size=text/refs["batch",cc,b,"stock"]["text"]))
    for cc,name in product(CC,NOVA):
        series = [r for r in rows if (r["cc"],r["name"])==(cc,name)]
        samples = [g[name] for k,g in groups.items() if k[0]==cc]
        assert len(series)==12 and len(samples)==72
        summary.append(dict(cc=cc,name=name,ms=median(samples)/1e6,
                            mid=median(r["ratio"] for r in series),
                            worst=max(r["ratio"] for r in series),
                            size=max(r["size"] for r in series)))
    return rows, summary


def execution(timings, refs, controls):
    series, rss, binaries = defaultdict(list), defaultdict(list), {}
    for seed in SEEDS:
        for k,r in zip(keys(),table(timings/f"builds-{seed}.csv"),strict=True):
            assert k==(r["task"],r["cc"],int(r["block"]),r["name"]) and int(r["seed"])==seed
            assert all(str(refs[k][f])==r[f] for f in ("source","object","public","exports","text"))
            assert re.fullmatch("[0-9a-f]{64}",r["sha"])
            assert all(int(r[f])>0 for f in ("bytes","emit_ns","unit_ns"))
            if k in controls:
                assert r["sha"] == controls[k]["sha"]
            assert binaries.setdefault(k,(r["sha"],r["bytes"])) == (r["sha"],r["bytes"])
        for (k,p),w in zip(product(keys(),PARTS),table(timings/f"warm-{seed}.csv"),strict=True):
            assert (*k,p,seed)==(w["task"],w["cc"],int(w["block"]),w["name"],w["part"],int(w["seed"]))
            assert 0 < int(w["ns"]) <= int(w["wall"]) and int(w["kib"]) >= 0
            rss[k].append(int(w["kib"]))
        pairs = table(timings/f"pairs-{seed}.csv")
        for r,line in zip(pairs,schedule(seed),strict=True):
            assert list(r)==PAIR and list(r.values())[:9]==list(map(str,line))
            _,_,t,cc,b,p,a,n,d = line
            for side,arm in (("a",a),("b",n)):
                assert 0<int(r[side+"_ns"])<=int(r[side+"_wall"]) and int(r[side+"_kib"])>=0
                rss[t,cc,b,arm].append(int(r[side+"_kib"]))
            an,bn = int(r["a_ns"]),int(r["b_ns"])
            series[cc,b,p,seed,a,n].append((bn/an,d,an,bn))
    expected = [(a,n) for n in ARMS for a in (C[:1] if n in C else C)]
    expected += [(n.removesuffix("_fast"),n) for n in FAST]
    assert set(series)=={(*k,a,n) for k in product(CC,BLOCKS,PARTS,SEEDS) for a,n in expected}
    data = {}
    for k,samples in sorted(series.items()):
        assert Counter(d for _,d,_,_ in samples)=={"AB":12,"BA":12}
        q1,mid,q3 = quantiles([v for v,_,_,_ in samples],method="inclusive")
        data[k] = dict(q25=q1,ratio=mid,q75=q3,
                       AB=median(v for v,d,_,_ in samples if d=="AB"),
                       BA=median(v for v,d,_,_ in samples if d=="BA"),
                       a_ns=median(x for _,_,x,_ in samples),b_ns=median(y for _,_,_,y in samples))
    rows = []
    for (cc,b,p,seed,a,n),values in data.items():
        usage = rss["batch",cc,b,n]
        relative = values["ratio"]/data[cc,b,p,seed,a,"stock"]["ratio"] if a in C else ""
        rows.append(dict(cc=cc,block=b,part=p,seed=seed,base=a,name=n,**values,to_stock=relative,
                         peak=max(usage),missing=usage.count(0)))
    return rows


def summarize(rows, direct):
    for cc,n in product(CC, FAST if direct else ARMS):
        g = [r for r in rows if (r["cc"],r["name"])==(cc,n) and (r["base"] not in C)==direct]
        assert len(g)==(24 if direct or n in C else 48)
        limit = 1.05 if direct else 1.10
        summary = dict(cc=cc,name=n,n=len(g),low=min(r["ratio"] for r in g),
                       mid=median(r["ratio"] for r in g),worst=max(r["ratio"] for r in g),
                       above=sum(r["ratio"]>limit for r in g),
                       AB=max(r["AB"] for r in g),BA=max(r["BA"] for r in g),
                       peak=max(r["peak"] for r in g),missing=any(r["missing"] for r in g))
        if not direct:
            for a in C:
                summary[a] = max((r["ratio"] for r in g if r["base"]==a),default="")
            summary["to_stock"] = max(r["to_stock"] for r in g)
        yield summary


def decision(rows, overview, direct, build):
    controls = [r["ratio"] for r in rows if r["base"]==r["name"]]
    assert len(controls)==48
    result = dict(self_low=min(controls), self_high=max(controls),
                  controls=sum(not .95<=v<=1.05 for v in controls),
                  rss=all(not r["missing"] and r["peak"]<=32768 for r in overview))
    valid = result["rss"] and not result["controls"]
    for n in FAST:
        pair, runtime, price = ([r for r in group if r["name"]==n] for group in (direct,overview,build))
        assert all({r["cc"] for r in g}==set(CC) and len(g)==2 for g in (pair,runtime,price))
        effect = all(r["mid"]<=.95 and r["worst"]<=1.05 for r in pair)
        gates = dict(both_c=all(r["worst"]<=1.10 for r in runtime),
                     build=all(r["worst"]<=2 for r in price),size=all(r["size"]<=1.5 for r in price))
        if n!="stock_fast":
            gates["half"] = all(r["to_stock"]<=.5 for r in runtime)
        result[n] = dict(**gates,direct=effect,hypothesis=valid and effect,
                         all_pass=valid and effect and all(gates.values()))
    return result


def process(checks,runs,timings,out):
    refs = reference(checks)
    assert set(refs)==set(keys())==set(product(("batch",),CC,BLOCKS,ARMS))
    assert environment(runs)==environment(timings)
    for k,r in refs.items():
        assert r["public"]==(1 if k[-1] in C else 26) and r["text"]>0
        assert all(re.fullmatch("[0-9a-f]{64}",r[f]) for f in ("exports","object","source"))
    prices, build = costs(runs,refs)
    rows = execution(timings,refs,known())
    overview, direct = (list(summarize(rows,d)) for d in (False,True))
    result = decision(rows,overview,direct,build)
    out.mkdir()
    for title,values in (("costs",prices),("build",build),("cells",rows),
                         ("overview",overview),("direct",direct)):
        save_csv(out/(title+".csv"),values)
    (out/"result.json").write_text(json.dumps(result,sort_keys=True,indent=1)+"\n")
    return result


if __name__=="__main__":
    p = ArgumentParser()
    for name in ("checks","runs","timings","out"):
        p.add_argument(name,type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(json.dumps(process(opt.checks,opt.runs,opt.timings,opt.out),sort_keys=True))
