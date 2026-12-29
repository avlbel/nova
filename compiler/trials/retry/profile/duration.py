"""Independent transfer control. Record every pair, verify the full order before reporting."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
import json
import os
from pathlib import Path
from random import Random
from shutil import which
from statistics import median
from tempfile import TemporaryDirectory

from model import HERE, inputs, frame, digest, PARTS, fingerprints, probes
from prepare import (ALL, CC, MANUAL, NOVA, build, compile_nova, meter, run, sample,
                     save_csv, sources, stamp, table)

SEEDS = 29191, 29192
ROUNDS = 30


def checked():
    rows = [json.loads(l) for l in (HERE/"checked.jsonl").read_text().splitlines()]
    assert [(r["cc"],r["name"],r["san"]) for r in rows] == [
        (cc,n,san) for cc in CC for n in ALL for san in ((False,True) if n!="rust" else (False,))]
    raw, plans, exports = sources()
    reply = b"".join((1).to_bytes(8,"little")+frame(t)[1] for t in (*probes(),*inputs().values()))
    assert {r["reply"] for r in rows} == {digest(reply)}
    for row in rows:
        n = row["name"]
        assert row["source"] == digest(raw[n].encode()) and row["cases"] == 70
        if n in NOVA and not row["san"]:
            assert row["plan"] == json.loads(json.dumps(plans.get(n,dict())))
            assert row["exports"] == exports
    return raw, {(r["cc"],r["name"]):r for r in rows if not r["san"]}


def orders(seed):
    # Williams design. Balance each arm's position and predecessor within a square.
    rng = Random(seed)
    for cc in CC:
        names = list(NOVA)
        rng.shuffle(names)
        for i in range(4):
            for j,k in enumerate((0,1,3,2)):
                yield seed, cc, i, j, names[(i+k)%4]


def groups():
    return [(cc,p,a,n) for cc in CC for p in PARTS for n in ALL
            for a in (MANUAL if n in NOVA else MANUAL[:1])]


def schedule(seed):
    data = groups()
    rng = Random(seed)
    directions = {}
    for k in data:
        directions[k] = ["AB","BA"]*(ROUNDS//2)
        rng.shuffle(directions[k])
    for i in range(ROUNDS):
        rng.shuffle(data)
        for k in data:
            yield seed,i,*k,directions[k][i]


def check_object(data, ref):
    for k in "object", "exports", "text":
        assert data[k] == ref[k], k


def series(folder, seed, root, raw, refs, fixtures):
    costs, builds, warm = [], [], []
    tool = meter(root)
    for _,cc,i,j,n in orders(seed):
        info,ns = compile_nova(root,cc,raw[n])
        check_object(info, refs[cc,n])
        costs.append(dict(seed=seed,cc=cc,square=i,position=j,name=n,ns=ns,object=info["object"]))
    save_csv(folder/f"costs-{seed}.csv", costs)
    exes = {}
    for cc in CC:
        for name in ALL:
            info = build(root,cc,name,raw[name])
            assert info["source"] == refs[cc,name]["source"]
            if name in NOVA:
                check_object(info, refs[cc,name])
            builds.append(dict(seed=seed,cc=cc,name=name,sha=info["sha"],source=info["source"],
                               bytes=info["bytes"],build_ns=info["build_ns"],
                               object=info.get("object",""),text=info.get("text","")))
            exe = exes[cc,name] = root/f"{cc}-{name}"
            (root/"exec").rename(exe)
    save_csv(folder/f"builds-{seed}.csv", builds)
    for (cc,n),exe in exes.items():
        for p in PARTS:
            ns,wall,kib = sample(tool,exe,fixtures[p])
            warm.append(dict(seed=seed,cc=cc,name=n,part=p,ns=ns,wall=wall,kib=kib))
    save_csv(folder/f"warm-{seed}.csv", warm)
    print(stamp(),seed,"warm",flush=True)
    with (folder/f"pairs-{seed}.csv").open("x", newline="") as out:
        w = csv.writer(out,lineterminator="\n")
        w.writerow("seed round cc part a b order a_ns b_ns a_wall b_wall a_kib b_kib".split())
        for line in schedule(seed):
            _,i,cc,p,a,b,order = line
            which_exe = {"A":exes[cc,a], "B":exes[cc,b]}
            pair = {s:sample(tool,which_exe[s],fixtures[p]) for s in order}
            w.writerow([*line, *(v for values in zip(pair["A"],pair["B"]) for v in values)])
    print(stamp(),seed,"finished",flush=True)


def measure(folder):
    if os.sched_getaffinity(0) != {0}:
        raise SystemExit("use taskset -c 0")
    folder.mkdir()
    raw, refs = checked()
    assert (HERE/"fingerprints.json").read_text()==fingerprints()
    names = ("gcc","clang","g++","clang++","rustc","goose","ld","python3")
    meta = dict(start=stamp(), affinity=[0], host=run(HERE,"uname","-smr").strip(),
                cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
                revision=run(HERE,"git","rev-parse","HEAD").strip(),
                tools={k:digest(Path(which(k)).read_bytes()) for k in names},
                driver=digest((HERE/"driver.c").read_bytes()),
                goose_adapter=digest((HERE/"goose_adapter.c").read_bytes()))
    with TemporaryDirectory() as work:
        fixtures = {}
        for part,text in inputs().items():
            data, answer = frame(text)
            path = Path(work)/part
            path.write_bytes(data)
            fixtures[part] = path,answer
        for seed in SEEDS:
            with TemporaryDirectory() as case:
                series(folder,seed,Path(case),raw,refs,fixtures)
    meta["end"] = stamp()
    (folder/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


def observations(folder, seed, refs):
    times, builds = defaultdict(list), {}
    for row,key in zip(table(folder/f"costs-{seed}.csv"),orders(seed),strict=True):
        assert tuple(row.values())[:5] == tuple(map(str,key))
        _,cc,i,j,n = key
        assert row["object"] == refs[cc,n]["object"] and int(row["ns"])>0
        times[cc,n].append(int(row["ns"]))
    keys = [(cc,n) for cc in CC for n in ALL]
    for r,key in zip(table(folder/f"builds-{seed}.csv"),keys,strict=True):
        assert (r["cc"],r["name"]) == key and int(r["seed"]) == seed
        assert r["source"] == refs[key]["source"] and len(r["sha"]) == 64
        assert int(r["bytes"]) > 0 and int(r["build_ns"]) > 0
        if key[1] in NOVA:
            assert r["object"] == refs[key]["object"] and int(r["text"]) == refs[key]["text"]
        builds[key] = r["sha"]
    peaks, ratios, elapsed = defaultdict(list), defaultdict(list), defaultdict(list)
    for r,k in zip(table(folder/f"warm-{seed}.csv"), ((cc,n,p) for cc,n in keys for p in PARTS), strict=True):
        assert int(r["seed"]) == seed and (r["cc"],r["name"],r["part"]) == k
        assert 0<int(r["ns"])<=int(r["wall"]) and int(r["kib"])>=0
        peaks[k].append(int(r["kib"]))
    for r,line in zip(table(folder/f"pairs-{seed}.csv"),schedule(seed),strict=True):
        assert list(r.values())[:7] == list(map(str,line))
        _,i,cc,p,a,n,o = line
        for side,arm in (("a",a),("b",n)):
            assert 0<int(r[side+"_ns"])<=int(r[side+"_wall"]) and int(r[side+"_kib"])>=0
            peaks[cc,arm,p].append(int(r[side+"_kib"]))
        ratios[cc,p,a,n,o].append(int(r["b_ns"])/int(r["a_ns"]))
        elapsed[cc,p,a,n].append(int(r["b_ns"]))
    cells, costs = [], []
    for cc,p,a,n in groups():
        ab,ba = (ratios[cc,p,a,n,o] for o in ("AB","BA"))
        rss = peaks[cc,n,p]
        assert len(ab)==len(ba)==ROUNDS//2 and len(rss)>ROUNDS
        cells.append(dict(seed=seed,cc=cc,part=p,base=a,name=n,ratio=median(ab+ba),
                          AB=median(ab),BA=median(ba),ns=median(elapsed[cc,p,a,n]),
                          peak=max(rss),unknown=rss.count(0)))
    for cc in CC:
        for n in NOVA:
            ns = median(times[cc,n])
            obj = refs[cc,n]
            costs.append(dict(seed=seed,cc=cc,name=n,ns=ns,ratio=ns/median(times[cc,"stock"]),
                              text=obj["text"],size=obj["text"]/refs[cc,"stock"]["text"]))
    return builds, cells, costs


def report(folder):
    meta = json.loads((folder/"env.json").read_text())
    assert meta["start"] < meta["end"] and meta["affinity"] == [0]
    assert meta["driver"] == digest((HERE/"driver.c").read_bytes())
    assert meta["goose_adapter"] == digest((HERE/"goose_adapter.c").read_bytes())
    assert (HERE/"fingerprints.json").read_text() == fingerprints()
    _, refs = checked()
    cells, costs, summary = [], [], []
    stable = {}
    for seed in SEEDS:
        builds, series_cells, prices = observations(folder,seed,refs)
        for k,sha in builds.items():
            stable.setdefault(k,set()).add(sha)
        cells.extend(series_cells)
        costs.extend(prices)
    stock = {(r["seed"],r["cc"],r["part"],r["base"]):r["ratio"] for r in cells if r["name"]=="stock"}
    for r in cells:
        r["versus_stock"] = r["ratio"]/stock[r["seed"],r["cc"],r["part"],r["base"]]
    for cc in CC:
        controls = [r for r in cells if r["cc"]==cc and r["name"]=="inplace"]
        for n in ALL:
            rows = [r for r in cells if r["cc"]==cc and r["name"]==n]
            prices = [r for r in costs if r["cc"]==cc and r["name"]==n]
            assert len(rows)==(8 if n in NOVA else 4)
            assert len(prices)==(2 if n in NOVA else 0)
            summary.append(dict(cc=cc,name=n,stable=len(stable[cc,n])==1,
                                controls=sum(not .95<=r["ratio"]<=1.05 for r in controls),
                                above=sum(r["ratio"]>1.10 for r in rows),
                                worst=max(r["ratio"] for r in rows),
                                order=max(max(r["AB"],r["BA"]) for r in rows),
                                stock=max(r["versus_stock"] for r in rows),
                                peak=max(r["peak"] for r in rows),missing=any(r["unknown"] for r in rows),
                                build=max((r["ratio"] for r in prices),default=None),
                                size=max((r["size"] for r in prices),default=None)))
    return dict(cells=cells,costs=costs,summary=summary)


def main():
    parser = ArgumentParser()
    parser.add_argument("--measure",type=Path)
    parser.add_argument("--runs",type=Path, default=HERE/"runs")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    if not __debug__ or args.measure and args.out:
        parser.error("keep assertions, separate --measure from --out")
    if args.measure:
        measure(args.measure)
    else:
        results = report(args.runs)
        with TemporaryDirectory() as work:
            folder = args.out or Path(work)/"score"
            folder.mkdir()
            for k,rows in results.items():
                dest = folder/(k+".csv")
                save_csv(dest,rows)
                if not args.out:
                    assert dest.read_bytes() == (HERE/"score"/dest.name).read_bytes()
            print(len(results["cells"]), "cells,", len(results["costs"]), "cost groups")


if __name__=="__main__":
    main()
