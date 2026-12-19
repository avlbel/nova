"""Pair each correct final program with the matching hand-written public classification."""
import argparse
from array import array
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick.case import DATA, HERE, SEATS, METHODS, digest
from trials.pick.oracle import level
from trials.pick.programs import DRIVER, build, final_programs, source
from trials.pick.score import tables
from trials.repair.native import invoke
from trials.repair.score import ORDERS, eligible
from versus_c.calls.measure import environment, read, write
from versus_c.goose.series import summarize

SEED, ROUNDS, REPS = 191223, 30, 256


def samples(*, modules=DATA, seed=SEED, level=level):
    assert array("Q").itemsize == 8 and sys.byteorder == "little"
    data = list(range(4096))*8
    Random(seed).shuffle(data)
    for m in modules:
        for order, xs in zip(ORDERS, (data,sorted(data)), strict=True):
            ys = [level(m,x) for x in xs]
            row = dict(module=m, order=order, count=len(xs), inputs=sha256(array("Q",xs)).hexdigest(),
                       outputs=sha256(array("Q",ys)).hexdigest())
            yield (m,order),(xs,ys,row)


def schedule(apps, seed=SEED):
    rng = Random(seed)
    keys = [(name,order) for name in apps for order in ORDERS]
    flips = {}
    for key in keys:
        choices = [0,1]*(ROUNDS//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j,(name,order) in enumerate(keys):
            yield dict(round=i, position=j, name=name, order=order, flip=flips[name,order][i])


def programs(tmp, apps, instrument, *, source=source, level=level):
    records = []
    for key,(m,mode,code) in apps.items():
        if instrument and mode in ("rust","go"):
            continue
        records.append(build(tmp/key,m,mode,code,instrument,source=source))
        for values in ([], [0], [1], [4095], [0,1,96,97,98]*3, list(range(4096))):
            assert invoke(tmp/key/"app",values)[0] == [level(m,x) for x in values]
    return records


def collect(tmp, root=None, instrument=False, *, seed=SEED, modules=DATA, level=level,
            final_programs=final_programs, source=source):
    if root and root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    apps, _ = final_programs()
    builds = programs(tmp, apps, instrument, source=source, level=level)
    inputs = dict(samples(modules=modules,seed=seed,level=level))
    for r in builds:
        for order in ORDERS:
            xs,ys,_ = inputs[r["module"],order]
            assert invoke(tmp/r["name"]/"app",xs,2)[0] == ys
    print("checked",len(builds),flush=True)
    if not root:
        return
    env = environment(cpu)
    env.update(seed=seed, rounds=ROUNDS, reps=REPS, gomaxprocs=os.getenv("GOMAXPROCS"))
    env["versions"]["go"] = sp.check_output(["go","version"], text=True).strip()
    env["goamd64"] = sp.check_output(["go","env","GOAMD64"], text=True).strip()
    data = []
    for row in schedule(apps,seed):
        if not row["position"]:
            print(row["round"]+1, file=sys.stderr, flush=True)
        name = row["name"]
        m = apps[name][0]
        xs, ys, _ = inputs[m,row["order"]]
        times, peaks = [0,0],[0,0]
        for side in (row["flip"],1-row["flip"]):
            app = name if side else "c_"+m
            got, times[side], peaks[side] = invoke(tmp/app/"app",xs,REPS)
            assert got == ys
        data.append(dict(row, ns_c=times[0], ns_app=times[1], peak_c=peaks[0], peak_app=peaks[1]))
    root.mkdir()
    write(root/"inputs.csv", [r for _,_,r in inputs.values()])
    write(root/"builds.csv", builds)
    write(root/"timing.csv", data)
    (root/"env.json").write_text(json.dumps(env,indent=2)+"\n")


def replay(root, *, seed=SEED, modules=DATA, level=level,
           final_programs=final_programs, source=source):
    apps, owners = final_programs()
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"],env["rounds"],env["reps"]) == (seed,ROUNDS,REPS)
    assert read(root/"inputs.csv") == [{k:str(v) for k,v in r.items()} for _,(_,_,r) in samples(modules=modules,seed=seed,level=level)]
    for row,(name,args) in zip(read(root/"builds.csv"),apps.items(),strict=True):
        assert (row["name"],row["module"],row["mode"]) == (name,*args[:2])
        assert row["source"] == digest(source(*args))
        assert row["driver"] == sha256(DRIVER.read_bytes()).hexdigest()
        assert min(int(row["ns"]),int(row["size"]))>0

    groups = {}
    for row, plan in zip(read(root/"timing.csv"),schedule(apps,seed),strict=True):
        assert all(row[k] == str(v) for k,v in plan.items())
        x,y,p,q = [int(row[k]) for k in ("ns_c","ns_app","peak_c","peak_app")]
        assert min(x,y,p,q)>0
        groups.setdefault((row["name"],row["order"]),[]).append((x,y,plan["flip"],q))
    print("name order medians_ms paired_percent [Q1,Q3] wins AB BA halves peak_max_KiB")
    stats = {}
    for (name,order),rows in sorted(groups.items()):
        assert len(rows)==ROUNDS and sum(r[2] for r in rows)==ROUNDS//2
        ratio = median(y/x for x,y,f,q in rows)
        peak = max(q for x,y,f,q in rows)
        stats.setdefault(name,{})[order] = ratio,peak
        print(name,order,summarize([(x/REPS/1e6,y/REPS/1e6,f) for x,y,f,q in rows]),peak)
    return owners,stats


def outcomes(costs, owners, stats, limit=1.10, exclude=None, contracts="none", *,
             methods=METHODS, modules=DATA, price_all=540):
    """Return full numerator, including costs of final failures, and two denominators."""
    rows = []
    for arm in methods:
        selected = [r for r in costs if r["arm"] == arm and int(r["block"]) != exclude]
        total = correct = qualified = complete = 0
        for r in selected:
            s = r["seat"]
            total += int(r["total"])
            if contracts == "used":
                total += int(r["spec"])
            elif contracts == "all":
                total += price_all
            elif contracts != "none":
                raise ValueError(contracts)
            good = 0
            for m in modules:
                key = owners.get((s,m))
                if key:
                    correct += 1
                    good += eligible(True,stats[key],limit)
            complete += good == len(modules)
            qualified += good
        rows.append(dict(arm=arm, total=total, correct=correct, qualified=qualified,
                         complete=complete, per=total/qualified if qualified else None))
    return rows


def win(rows):
    by_arm = {r["arm"]:r for r in rows}
    ask = by_arm["ask"]
    return all(r["per"] is not None and ask["per"] is not None and ask["per"] < r["per"]
               and ask["qualified"] >= r["qualified"] and ask["correct"] >= r["correct"]
               for arm,r in by_arm.items() if arm != "ask")


def report(root):
    owners, stats = replay(root)
    costs, _ = tables()
    print("limit contract arm total correct qualified complete tokens_per_qualified")
    for threshold in (1.10,1.25):
        for price in ("none","used","all"):
            rows = outcomes(costs,owners,stats,threshold,contracts=price)
            for r in rows:
                print(threshold,price,*r.values())
            dropped = [win(outcomes(costs,owners,stats,threshold,k,price)) for k in range(6)]
            print("ask wins",win(rows),"drops",sum(dropped),"/6")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--run",type=Path)
    a.add_argument("--sanitize",action="store_true")
    a.add_argument("--check",action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.check or args.sanitize:
        with tempfile.TemporaryDirectory() as tmp:
            collect(Path(tmp), args.run, args.sanitize)
    if not (args.sanitize or args.check):
        report(args.run or HERE/"native")
