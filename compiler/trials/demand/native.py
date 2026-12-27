"""Measure only correctly repaired programs, with the original vector interface."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from cases import ROOT, TASKS, digest
from judge import b4, big, measure as weave, program, programs, sealed, small, verify_kit
from score import finals
import foreign
from trials.pick import measure as prior
from trials.repair.native import FLAGS, SAN, invoke
from trials.repair.score import MAX_KIB, ORDERS
from versus_c.calls.measure import environment, read, write

SEEDS = (201701, 201702)
SERIES = ("first", "repeat")
NOVA = ("b4", "nova")
EXTERNAL = (*programs.REFS, *foreign.MODES)


def matrix():
    cases, owners = {}, {}
    for task in TASKS:
        for mode in EXTERNAL:
            cases[mode+"_"+task] = (task,mode,"")
    unique = {}
    for seat, task, code in finals():
        first = unique.setdefault((task,code), task+"_"+seat)
        owners[seat,task] = first
        for mode in NOVA:
            cases[mode+"_"+first] = (task,mode,code)
    return cases, owners


def source(task, mode, code):
    if mode in NOVA:
        return program(task,code)
    if mode in foreign.MODES:
        return foreign.source(task,mode)
    return (programs.source("C",mode,code) if task == "P" else weave.source("B",mode,code))


def level(task,x):
    return small.level("C",x) if task == "P" else big.level("B",x)


def host(mode):
    return foreign.driver(mode) if mode in foreign.MODES else programs.DRIVER.read_bytes()


def compile_one(kit, folder, task, mode, code, san):
    if mode in foreign.MODES:
        assert not san
        return foreign.build(folder, task, mode)
    if mode != "b4":
        return programs.build(folder, task, mode, code, san, source=source)
    folder.mkdir()
    flags = FLAGS + (SAN if san else [])
    begin = perf_counter_ns()
    text = program(task,code)
    c = b4(kit,text)
    assert c
    (folder/"work.c").write_text(c+programs.BRIDGE)
    for input_path, output in ((programs.DRIVER,"driver.o"), ("work.c","work.o")):
        sp.run(["cc", *flags, "-std=c11", "-c", input_path, "-o", output],
               check=True, cwd=folder, timeout=100)
    sp.run(["cc", *flags, "driver.o", "work.o", "-o","app"], cwd=folder, check=True, timeout=100)
    elapsed = perf_counter_ns()-begin
    exe = folder/"app"
    return dict(name=folder.name, module=task, mode=mode, ns=elapsed, size=exe.stat().st_size,
                source=digest(text), driver=sha256(host(mode)).hexdigest(), binary=sha256(exe.read_bytes()).hexdigest())


def compile_all(kit,tmp,apps,inputs,san):
    records = []
    for name,(m,mode,code) in apps.items():
        if san and mode not in ("nova","b4","c","cpp","goose"):
            continue
        row = compile_one(kit, tmp/name, m, mode, code, san)
        exe = tmp/name/"app"
        assert row["source"] == digest(source(m,mode,code))
        assert row["driver"] == sha256(host(mode)).hexdigest()
        assert row["binary"] == sha256(exe.read_bytes()).hexdigest()
        records.append(row)
        for xs in ([], [0], [1], [4095], [0,1,96,97,98,1211,1621]*3, list(range(4096))):
            assert invoke(exe,xs)[0] == [level(m,x) for x in xs], (m,mode)
        for order in ORDERS:
            xs,ys,_ = inputs[m,order]
            assert invoke(exe,xs,2)[0] == ys
        print("checked",name,flush=True)
    return records


def collect(kit, tmp, folder, seed, san):
    os.sched_setaffinity(0, {0})
    stamp = verify_kit(kit)
    apps, _ = matrix()
    inputs = dict(prior.samples(modules=TASKS,seed=seed,level=level))
    rows = compile_all(kit,tmp,apps,inputs,san)
    if san:
        return
    env = environment(0)
    env.update(seed=seed, flags=FLAGS, rounds=prior.ROUNDS, reps=prior.REPS, kit=stamp,
               bridge=digest(programs.BRIDGE), gomaxprocs=os.getenv("GOMAXPROCS"),
               goamd64=sp.check_output(["go","env","GOAMD64"],text=True).strip(),
               blood=foreign.BLOOD_FLAGS, package=sha256(foreign.PACKAGE).hexdigest(),
               zig=foreign.ZIG_FLAGS)
    for tool, opt in (("zig","version"), ("blood","--version"), ("go","version")):
        env["versions"][tool] = sp.check_output([tool,opt],text=True).strip().splitlines()[0]
    timing = []
    for row in prior.schedule(apps, seed):
        if not row["position"]:
            print("round",row["round"]+1,flush=True)
        name = row["name"]
        m = apps[name][0]
        xs, ys, _ = inputs[m,row["order"]]
        times, peaks = [0,0],[0,0]
        for side in (row["flip"],1-row["flip"]):
            exe = tmp/(name if side else "c_"+m)/"app"
            actual,times[side],peaks[side] = invoke(exe,xs,prior.REPS)
            assert actual == ys
        timing.append(dict(row,ns_c=times[0],ns_app=times[1],peak_c=peaks[0],peak_app=peaks[1]))
    folder.mkdir()
    write(folder/"inputs.csv", [r for _,_,r in inputs.values()])
    write(folder/"builds.csv",rows)
    write(folder/"timing.csv",timing)
    (folder/"env.json").write_text(json.dumps(env,indent=2)+"\n")


def replay(folder, seed):
    data = json.loads((folder/"env.json").read_text())
    assert (data["cpu"],data["rounds"],data["reps"],data["seed"]) == (0,30,256,seed)
    assert data["flags"] == FLAGS and data["bridge"] == digest(programs.BRIDGE)
    assert data["package"] == sha256(foreign.PACKAGE).hexdigest()
    assert data["blood"] == foreign.BLOOD_FLAGS and data["zig"] == foreign.ZIG_FLAGS
    assert data["kit"] == json.loads((ROOT / "preparation.json").read_text())["kit"]
    apps,owners = matrix()
    samples = prior.samples(modules=TASKS,seed=seed,level=level)
    assert read(folder/"inputs.csv") == [{k:str(v) for k,v in r.items()} for _,(_,_,r) in samples]
    for row,(name,args) in zip(read(folder/"builds.csv"),apps.items(),strict=True):
        assert (row["name"],row["module"],row["mode"]) == (name,*args[:2])
        assert row["source"] == digest(source(*args))
        assert row["driver"] == sha256(host(args[1])).hexdigest()
        assert min(int(row["ns"]),int(row["size"])) > 0
    groups = {}
    for row, plan in zip(read(folder/"timing.csv"),prior.schedule(apps,seed),strict=True):
        assert all(row[k] == str(v) for k,v in plan.items())
        x,y,p,q = [int(row[k]) for k in ("ns_c","ns_app","peak_c","peak_app")]
        assert min(x,y,p,q)>0
        groups.setdefault((row["name"],row["order"]),[]).append((y/x,q,plan["flip"]))
    stats = {}
    for (name,order),rows in sorted(groups.items()):
        assert len(rows)==30 and sum(r[2] for r in rows)==15
        stats[name,order] = median(t for t,_,_ in rows),max(p for _,p,_ in rows)
    return owners,stats


def outcomes():
    rounds = [replay(ROOT/d,seed) for d,seed in zip(SERIES,SEEDS,strict=True)]
    assert rounds[0][0] == rounds[1][0]
    stats = {}
    for name in matrix()[0]:
        group = [s[name,order] for _,s in rounds for order in ORDERS]
        stats[name] = max(t for t,_ in group),max(p for _,p in group)
        print(name, *(f"{t:.4f}" for t,_ in group),stats[name][1])
    rows = read(ROOT/"scores.csv")
    print("backend limit focus price(all) correct qualified tokens_per_pass no_prep amortized")
    for mode in NOVA:
        for limit in (1.10,1.25):
            for flag in ("0","1"):
                block = [r for r in rows if r["access"] == flag]
                good = [(r["seat"], r["task"]) for r in block if r["final"] == "ok"]
                scores = [stats[mode+"_"+rounds[0][0][key]] for key in good]
                wins = sum(r <= limit and p <= MAX_KIB for r,p in scores)
                base = sum(int(r["total"]) for r in block)
                prep = sum(int(r["preparation"]) for r in block)
                print(mode,limit,flag,base+prep,len(good),wins,
                      *[round(n/wins,2) if wins else None for n in (base+prep,base,base+prep/12)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__ or bool(args.kit) != bool(args.new or args.sanitize) or (args.new and args.sanitize):
        parser.error("keep assertions, use --kit with either --new or --sanitize")
    if args.new and args.new.exists():
        parser.error("need a fresh directory")
    sealed()
    if args.kit:
        seed = SEEDS[args.second]
        with tempfile.TemporaryDirectory() as work:
            collect(args.kit,Path(work),args.new,seed,args.sanitize)
        if args.new:
            replay(args.new,seed)
    else:
        outcomes()
