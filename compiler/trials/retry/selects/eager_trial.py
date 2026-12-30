"""Direct extra controls on the unchanged profile corpus, time per four walks."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from itertools import product
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

from eager import HERE, s, old, base, sources, ALL, NOVA, digest
import increment as inc

SEEDS = 30145,30146
PAIRS = (("inplace","inplace"),("value","value"),*((a,"eager") for a in ALL))


def groups():
    return [(cc,p,a,n) for cc,p in product(base.CC,inc.PARTS) for a,n in PAIRS]


def schedule(seed):
    with patch.object(s.ct.matrix,"groups",groups),patch.object(s.ct,"ROUNDS",144):
        yield from s.ct.schedule(seed)


def checked():
    prior = {}
    raw = sources()[0]
    for seed in s.SEEDS:
        for r in old.table(HERE/f"runs/builds-{seed}.csv"):
            if r["name"] not in ALL:
                continue
            k = r["cc"],r["name"]
            assert r["source"]==digest(raw[k[1]].encode())
            item = {v:r[v] for v in ("source","sha","object","text","bytes")}
            assert prior.setdefault(k,item)==item
    assert len(prior)==12
    objects = {k:v["object"] for k,v in prior.items()}
    for row in json.loads((HERE/"eager.json").read_text())["checks"]:
        assert row["source"]==digest(raw["eager"].encode()) and row["cases"]==70
        if not row["san"]:
            objects[row["cc"],"eager"] = row["asm"]["object"]
    assert len(objects)==14
    return raw,prior,objects


def machine(wd,cc,n,raw,refs):
    with patch.object(old,"NOVA",NOVA):
        data = old.build(wd,cc,n,raw[n])
    assert data["source"]==digest(raw[n].encode())
    if n!="eager":
        assert all(str(data[k])==v for k,v in refs[cc,n].items())
    return data


def frozen():
    files = ("eager.json","runs/env.json","runs/builds-30141.csv","runs/builds-30142.csv")
    return {f:digest((HERE/f).read_bytes()) for f in files}


def measure(folder):
    assert os.sched_getaffinity(0)=={0} and not old.run(HERE,"git","status","--porcelain")
    raw,refs,objects = checked()
    env = json.loads((HERE/"runs/env.json").read_text())
    names = ("gcc","clang","python3","ld")
    for name in names:
        assert digest(Path(inc.which(name)).read_bytes())==env["tools"][name]
    assert Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip()==env["cpu"]
    folder.mkdir()
    meta = dict(start=old.stamp(),cpu=env["cpu"],tools={n:env["tools"][n] for n in names},affinity=[0],sources=frozen(),
                revision=old.run(HERE,"git","rev-parse","HEAD").strip())
    with patch.multiple(inc,ALL=ALL,machine=machine,schedule=schedule):
        for seed in SEEDS:
            with TemporaryDirectory() as work:
                inc.series(folder,Path(work),seed,raw,refs,objects)
            print(seed,old.stamp(),flush=True)
    (folder/"env.json").write_text(json.dumps(dict(meta,end=old.stamp()),sort_keys=True,indent=1)+"\n")


def report(folder,out):
    _,refs,objects = checked()
    prior = json.loads((HERE/"runs/env.json").read_text())
    meta = json.loads((folder/"env.json").read_text())
    assert meta["start"]<meta["end"] and meta["sources"]==frozen()
    assert all(meta[k]==prior[k] for k in ("cpu","affinity"))
    assert meta["tools"]=={k:prior["tools"][k] for k in ("gcc","clang","python3","ld")}
    rows,hashes = [],{}
    for seed in SEEDS:
        for k,r in zip(product(base.CC,ALL),old.table(folder/f"builds-{seed}.csv"),strict=True):
            assert k==(r["cc"],r["name"]) and r["object"]==objects[k] and int(r["ns"])>0
            assert len(r["sha"])==64 and hashes.setdefault(k,r["sha"])==r["sha"]
            if k in refs:
                assert r["sha"]==refs[k]["sha"]
        rss = defaultdict(list)
        for k,r in zip(product(base.CC,ALL,inc.PARTS),old.table(folder/f"warm-{seed}.csv"),strict=True):
            assert k==(r["cc"],r["name"],r["part"]) and 0<int(r["ns"])<=int(r["wall"])
            rss[k].append(int(r["kib"]))
        ratios,visits = defaultdict(list),Counter()
        for line,r in zip(schedule(seed),old.table(folder/f"pairs-{seed}.csv"),strict=True):
            assert list(r.values())[:7]==list(map(str,line))
            _,i,cc,p,a,n,o = line
            for side,name in (("A",a),("B",n)):
                assert 0<int(r[side+"_ns"])<=int(r[side+"_wall"])
                rss[cc,name,p].append(int(r[side+"_kib"]))
            ratios[cc,p,a,n,o].append(int(r["B_ns"])/int(r["A_ns"]))
            visits[i//8,cc,p,a,n,o] += 1
        assert len(visits)==1296 and set(visits.values())=={4}
        for cc,p,a,n in groups():
            ab,ba = (ratios[cc,p,a,n,o] for o in ("AB","BA"))
            assert len(ab)==len(ba)==72
            usage = rss[cc,n,p]+rss[cc,a,p]
            mid = median(ab+ba)
            rows.append(dict(seed=seed,cc=cc,part=p,base=a,name=n,ratio=mid,AB=median(ab),BA=median(ba),
                             peak=max(usage),missing=sum(k<=0 for k in usage),same=hashes[cc,n]==hashes[cc,a]))
    assert len(rows)==72
    sizes = {r["cc"]:r["asm"]["text"] for r in json.loads((HERE/"eager.json").read_text())["checks"]
             if not r["san"]}
    stock = {r["cc"]:r["text"] for r in map(json.loads,(HERE/"assembly.jsonl").read_text().splitlines())
             if r["name"]=="stock"}
    controls = [r for r in rows if r["base"]==r["name"]]
    result = dict(controls=sum(not .95<=r["ratio"]<=1.05 for r in controls),
                  memory=all(not r["missing"] and r["peak"]<=32768 for r in rows),
                  select=all(r["ratio"]<=(.95 if r["part"]=="shuffle" else 1.05)
                             for r in rows if r["base"]=="select"),
                  inner=all(r["ratio"]<=1.05 for r in rows if r["base"]=="inner"),
                  manual=all(r["ratio"]<=1.10 for r in rows if r["base"] in old.MANUAL and r["name"]=="eager"),
                  size={cc:sizes[cc]/stock[cc] for cc in base.CC})
    result["supported"] = result["select"] and not result["controls"] and result["memory"]
    out.mkdir()
    old.save_csv(out/"cells.csv",rows)
    (out/"decision.json").write_text(json.dumps(result,sort_keys=True,indent=1)+"\n")
    return result


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("--data",type=Path,default=HERE/"extra")
    opt = p.add_mutually_exclusive_group()
    opt.add_argument("--measure",type=Path)
    opt.add_argument("--out",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.measure:
        measure(args.measure)
    else:
        with TemporaryDirectory() as work:
            folder = args.out or Path(work)/"out"
            print(report(args.data,folder))
            if not args.out:
                for f in folder.iterdir():
                    assert f.read_bytes()==(HERE/"extra_score"/f.name).read_bytes()
