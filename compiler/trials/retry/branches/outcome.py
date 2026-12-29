"""Charge all messages and attempts, then enforce the predeclared Queue gates."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from statistics import median

from native import BASE, SEEDS, accepted, compare, save_csv, scoring, study, table, verify
from round import MODES, seats

GATES = ("correct","first_c_110","both_c_110")
LIMIT = 32768


def exact(rows, column):
    pairs = {(r["block"],r["repeat"]) for r in rows}
    assert len(pairs) == 18
    values = Counter({0:1})
    observed = 0
    for b,i in sorted(pairs):
        pair = {r["mode"]:r[column] for r in rows if (r["block"],r["repeat"]) == (b,i)}
        delta = pair["elseif"]-pair["base"]
        observed += delta
        changed = Counter()
        for v,count in values.items():
            changed[v+delta] += count
            changed[v-delta] += count
        values = changed
    assert sum(values.values()) == 2**18
    hits = sum(n for v,n in values.items() if abs(v)>=abs(observed))
    return dict(delta=observed, hits=hits, total=2**18, p=hits/(2**18))


def charge(rows):
    for drop in range(-1,6):
        for mode in MODES:
            group = [r for r in rows if r["mode"]==mode and r["block"]!=drop]
            assert len(group) == (18 if drop<0 else 15)
            total = sum(r["tokens"] for r in group)
            for k in ("first","pre","updated","correct","both_versions","fixed_base","fixed_elseif",
                      *(v+"_"+str(threshold) for v in ("first_c","both_c","orders") for threshold in (110,125,150))):
                n = sum(r[k] for r in group)
                yield dict(drop=drop,mode=mode,criterion=k,n=n,tokens=total,price=total/n if n else "")


def decide(charges, rows, quality):
    prices = {(r["drop"],r["mode"],r["criterion"]): r for r in charges}
    goals = {}
    for gate in GATES:
        lower = []
        for drop in range(-1,6):
            a,b = (prices[drop,v,gate]["price"] for v in MODES)
            lower.append((1-b/a) if a and b else None)
        goals[gate] = lower
    def diff(key):
        return prices[-1,"elseif",key]["n"] - prices[-1,"base",key]["n"]
    clean = all(r["complete"] and r["stale"] == 1 for r in rows)
    costs = all(p[0] is not None and p[0] >= .03 and all(x is not None and x>0 for x in p[1:])
                for p in goals.values())
    passed = all(quality.values()) and clean and diff("first")>0 and diff("correct")>=0 and costs
    return dict(quality=quality, complete=clean, savings=goals, pass_all=passed,
                tests={name:exact(rows,name) for name in ("tokens","first")})


def score(checks, runs, out, omit):
    verify()
    files, people = accepted(checks)
    assert [{k:str(v) for k,v in row.items()} for row in people] == table(runs/"results.csv")
    with study():
        for seed in SEEDS:
            compare(table(runs/f"builds-{seed}.csv"))
        cells, variants, quality = scoring.cells(runs,files)
    refs = {(r["block"],r["name"],r["base"]):r for r in variants}
    for r in people:
        r["both_versions"] = r["pre"]*r["correct"]
        key = "n"+r["sha"][:16]
        candidates = [refs[r["block"],key,k] for k in BASE["Q"]] if r["correct"] else []
        r["main"],r["second"] = [c["worst"] for c in candidates] or ["",""]
        r["peak"] = max((c["peak"] for c in candidates),default="")
        for pct in (110,125,150):
            for name,rows,metric in (("first_c",candidates[:1],"worst"),("both_c",candidates,"worst"),
                                     ("orders",candidates,"orders")):
                r[f"{name}_{pct}"] = int(bool(rows) and all(0<c["peak"]<=LIMIT and c[metric]<=pct/100
                                                             for c in rows))
    prices = list(charge(people))
    data = decide(prices,people,quality)
    data["omitted_pairs"] = omit
    data["recommend"] = data["pass_all"] and not omit
    out.mkdir()
    for name,rows in [("cells",cells),("variants",variants),("people",people),("prices",prices)]:
        save_csv(out/(name+".csv"),rows)
    if omit:
        pairs = {seats()[s][:2] for s in omit}
        kept = [r for r in people if (r["block"],r["repeat"]) not in pairs]
        cut = []
        for v in MODES:
            group = [r for r in kept if r["mode"] == v]
            total = sum(r["tokens"] for r in group)
            for k in ("first",*GATES):
                n = sum(r[k] for r in group)
                cut.append(dict(mode=v,criterion=k,sessions=len(group),n=n,tokens=total,price=total/n if n else ""))
        save_csv(out/"sensitivity.csv",cut)
    log = json.dumps(data,sort_keys=True,indent=1)
    (out/"result.json").write_text(log+"\n")
    print(log)


if __name__ == "__main__":
    p = ArgumentParser()
    for key in ("checks","runs","out"):
        p.add_argument(key,type=Path)
    p.add_argument("--unblinded", nargs="+", default=["q13"], choices=seats())
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    score(opt.checks,opt.runs,opt.out,opt.unblinded)
