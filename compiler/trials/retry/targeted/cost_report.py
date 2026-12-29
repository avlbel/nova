"""Recompute the assembly-cost tables from saved data. No C compilation or clock."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import permutations
import json
from pathlib import Path
from statistics import median

from cost import ARMS, BLOCKS, CC, COLUMNS, FLAGS, KEYS, SEEDS, TASKS, checks, schedule
from records import save_csv, table

ORDERS = {"+".join(order) for order in permutations(ARMS)}
METRICS = ("emit_ns", "unit_ns")


def validate(controls, runs):
    certified = checks(controls)
    env = json.loads((controls/"environment.json").read_text())
    actual = json.loads((runs/"environment.json").read_text())
    assert actual["affinity"]==[0] and actual["flags"]==list(FLAGS)
    for k in ("cpu","tools","flags","python"):
        assert env[k]==actual[k]
    groups, orders, rounds = defaultdict(dict), defaultdict(Counter), defaultdict(Counter)
    for seed in SEEDS:
        rows = table(runs/f"times-{seed}.csv")
        for r,expected in zip(rows,schedule(seed),strict=True):
            assert list(r)==COLUMNS and list(r.values())[:9]==list(map(str,expected))
            _,round_no,_,task,cc,b,order,j,name = expected
            ref = certified[task,cc,b,name]
            assert all(r[k]==str(ref[k]) for k in ("source","object","text"))
            assert all(int(r[k])>0 for k in METRICS)
            group = groups[task,cc,b,seed,round_no,order]
            assert name not in group and order.split("+")[j]==name
            group[name] = r
            if j == 0:
                orders[task,cc,b][order]+=1
                rounds[task,cc,seed,round_no][order]+=1
    assert len(groups)==len(KEYS)*6 and len(orders)==len(KEYS)
    assert all(c==Counter(ORDERS) for c in orders.values())
    assert all(sorted(c.values())==[2,2,2] for c in rounds.values())
    assert all(set(g)==set(ARMS) for g in groups.values())
    return groups


def triples(groups):
    for (t,cc,b,seed,r,order),g in sorted(groups.items()):
        for metric in METRICS:
            times = {n:int(g[n][metric]) for n in ARMS}
            yield dict(task=t,cc=cc,block=b,seed=seed,round=r,order=order,metric=metric,
                       full=times["owner"]/times["stock"],
                       single=times["targeted"]/times["stock"],
                       relative=times["targeted"]/times["owner"], **times)


def summary(rows, groups):
    for t in TASKS:
        for cc in CC:
            variants = [g for k,g in groups.items() if k[:2]==(t,cc)]
            assert len(variants)==36
            for metric in METRICS:
                series = [r for r in rows if (r["task"],r["cc"],r["metric"])==(t,cc,metric)]
                assert len(series)==36
                for name in ARMS:
                    sizes = [int(g[name]["text"]) for g in variants]
                    times = [r[name] for r in series]
                    yield dict(task=t,cc=cc,metric=metric,arm=name,n=len(times),
                               ms=median(times)/1e6,
                               cost=median(times)/median(r["stock"] for r in series),
                               paired=median(r[name]/r["stock"] for r in series),
                               to_owner=median(r[name]/r["owner"] for r in series),
                               text=median(sizes),
                               size=max(int(g[name]["text"])/int(g["stock"]["text"]) for g in variants))


def transitions(rows, fields, count):
    index = defaultdict(list)
    for row in rows:
        index[tuple(row[k] for k in fields)].append(row)
    for key, group in sorted(index.items()):
        assert len(group)==count
        values = {k:median(r[k] for r in group) for k in ("full","single","relative")}
        yield dict(zip(fields,key),n=len(group),**values)


def decision(cells, overview):
    report = {}
    for task in TASKS:
        for cc in CC:
            def match(r):
                return (r["task"],r["cc"],r["metric"])==(task,cc,"unit_ns")
            selected, = (r for r in overview if match(r) and r["arm"]=="targeted")
            values = [r for r in cells if match(r)]
            assert len(values)==2*len(BLOCKS)
            relative = max(r["relative"] for r in values)
            report[task+"-"+cc] = dict(build=selected["cost"]<=2, size=selected["size"]<=1.5,
                                        always_lower=relative<1, worst_to_owner=relative,
                                        worst_to_stock=max(r["single"] for r in values))
    return report


def process(controls,runs,out):
    groups = validate(controls,runs)
    rows = list(triples(groups))
    overview = list(summary(rows,groups))
    axes = ("task","cc","metric")
    cells = list(transitions(rows,axes+("block","seed"),3))
    orders = list(transitions(rows,axes+("order",),6))
    report = json.dumps(decision(cells,overview),sort_keys=True,indent=1)
    out.mkdir()
    for title,source in (("triples",rows),("overview",overview),("cells",cells),("orders",orders)):
        save_csv(out/(title+".csv"),source)
    (out/"result.json").write_text(report+"\n")
    print(report)


if __name__=="__main__":
    p = ArgumentParser()
    for key in ("checks","runs","output"):
        p.add_argument(key,type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    process(args.checks,args.runs,args.output)
