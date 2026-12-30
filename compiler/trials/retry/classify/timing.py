"""Preserve the profile schedule and pair validator, adding direct algorithm controls."""
from argparse import ArgumentParser
from itertools import product
import json
import os
from pathlib import Path
from random import Random
from shutil import which
from tempfile import TemporaryDirectory
from unittest.mock import patch

from controls import (CC, ALL, NOVA, EXTRA, MANUAL, BLOOD, HERE, build, checked, old,
                      digest, driver_text, fingerprints)
import duration as original
from model import PARTS, frame, inputs

SEEDS = 29251,29252
DIRECT = dict(zip(EXTRA,("carry","carry_root")))
ROUNDS = 30


def orders(seed):
    rng = Random(seed)
    for cc in CC:
        names = list(NOVA)
        rng.shuffle(names)
        for i in range(6):
            for j,k in enumerate((0,1,5,2,4,3)):
                yield seed,cc,i,j,names[(i+k)%6]


def groups():
    return [(cc,p,a,n) for cc,p,n in product(CC,PARTS,ALL) for a in
            (MANUAL+((DIRECT[n],) if n in DIRECT else ()) if n in NOVA else MANUAL[:1])]


def experiment():
    return patch.multiple(original,ALL=ALL,NOVA=NOVA,orders=orders,groups=groups,
                          ROUNDS=ROUNDS,SEEDS=SEEDS,build=build)


def frozen():
    paths = {f:(HERE/f).read_bytes() for f in BLOOD}
    paths.update({f:(old.HERE/f).read_bytes() for f in ("driver.c","goose_adapter.c","fingerprints.json")})
    paths["driver_blood"] = driver_text("blood").encode()
    for f in ("checked.jsonl","boundaries.jsonl"):
        paths[f] = (HERE/f).read_bytes()
    return {f:digest(b) for f,b in paths.items()}


def measure(folder):
    assert os.sched_getaffinity(0)=={0} and original.ROUNDS==ROUNDS
    assert not old.run(HERE,"git","status","--porcelain")
    raw,refs = checked()
    checks = frozen()
    assert (old.HERE/"fingerprints.json").read_text()==fingerprints()
    names = ("gcc","clang","g++","clang++","rustc","goose","zig","blood","ld","python3")
    meta = dict(start=old.stamp(),affinity=[0],host=old.run(HERE,"uname","-smr").strip(),
                cpu=Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip(),
                revision=old.run(HERE,"git","rev-parse","HEAD").strip(),sources=checks,
                tools={k:digest(Path(which(k)).read_bytes()) for k in names})
    folder.mkdir()
    with TemporaryDirectory() as work,experiment():
        fixtures = {}
        for part,text in inputs().items():
            data,answer = frame(text)
            path = Path(work)/part
            path.write_bytes(data)
            fixtures[part] = path,answer
        for seed in SEEDS:
            with TemporaryDirectory() as case:
                original.series(folder,seed,Path(case),raw,refs,fixtures)
    assert frozen()==checks
    meta["end"] = old.stamp()
    (folder/"env.json").write_text(json.dumps(meta,sort_keys=True,indent=1)+"\n")


def decisions(cells,costs):
    outputs = []
    for cc in CC:
        machines = [r for r in cells if r["cc"]==cc]
        controls = [r for r in machines if r["name"]=="inplace"]
        assert len(controls)==4
        for name in EXTRA:
            group = [r for r in machines if r["name"]==name]
            direct = [r for r in group if r["base"]==DIRECT[name]]
            base = [r for r in group if r["base"] in old.MANUAL]
            condition = [r for r in group if r["base"]=="condition"]
            price = [r for r in costs if r["cc"]==cc and r["name"]==name]
            assert len(direct)==len(condition)==4 and len(base)==8 and len(price)==2
            gates = dict(controls=all(.95<=r["ratio"]<=1.05 for r in controls),
                         memory=all(not r["unknown"] and 0<r["peak"]<=32768 for r in machines),
                         effect=all(r["ratio"]<=(.95 if r["part"]=="shuffle" else 1.05) for r in direct),
                         tables=all(r["ratio"]<=1.10 for r in base),
                         stock=all(r["versus_stock"]<=.50 for r in base+condition),
                         build=all(r["ratio"]<=2 for r in price),
                         size=all(r["size"]<=1.50 for r in price))
            outputs.append(dict(cc=cc,name=name,**gates,passed=all(gates.values())))
    return outputs


def report(folder):
    meta = json.loads((folder/"env.json").read_text())
    assert meta["start"]<meta["end"] and meta["affinity"]==[0] and meta["sources"]==frozen()
    _,refs = checked()
    cells,costs,stable = [],[],{}
    with experiment():
        for seed in SEEDS:
            builds,rows,prices = original.observations(folder,seed,refs)
            for k,sha in builds.items():
                stable.setdefault(k,set()).add(sha)
            for r in prices:
                r["rodata"] = refs[r["cc"],r["name"]]["rodata"]
            cells.extend(rows)
            costs.extend(prices)
    assert len(cells)==224 and len(costs)==24
    stock = {(r["seed"],r["cc"],r["part"],r["base"]):r["ratio"] for r in cells if r["name"]=="stock"}
    for r in cells:
        r["stable"] = len(stable[r["cc"],r["name"]])==1
        key = r["seed"],r["cc"],r["part"],r["base"]
        r["versus_stock"] = r["ratio"]/stock[key] if r["base"] in MANUAL else None
    return dict(cells=cells,costs=costs,gates=decisions(cells,costs))


def main():
    parser = ArgumentParser()
    parser.add_argument("--measure",type=Path)
    parser.add_argument("--runs",type=Path,default=HERE/"runs")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    if not __debug__ or args.measure and args.out:
        parser.error("keep assertions, separate --measure from --out")
    if args.measure:
        measure(args.measure)
        return
    results = report(args.runs)
    with TemporaryDirectory() as work:
        folder = args.out or Path(work)/"score"
        folder.mkdir()
        for k,rows in results.items():
            dest = folder/(k+".csv")
            old.save_csv(dest,rows)
            if not args.out:
                assert dest.read_bytes()==(HERE/"score"/dest.name).read_bytes()
        print((folder/"gates.csv").read_text(),end="")


if __name__=="__main__":
    main()
