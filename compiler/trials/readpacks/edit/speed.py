"""Direct paired ratios, pooling B4 by verified binary identity inside each task."""
from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles
from unittest.mock import patch
from assignment import HERE, runpacks
from preflight import SEEDS, verify

PROGRAMS = HERE/"programs.json"
native = runpacks.native


def collect(kit, target, san, seed):
    original = runpacks.build
    identical = {}

    def build(kit, folder, key, src, san):
        row = original(kit,folder,key,src,san)
        mode,task,_ = key
        if mode == "b4" and not san:
            data = (folder/"app").read_bytes()
            assert runpacks.digest(data) == row["binary"]
            assert identical.setdefault((task,row["binary"]),data) == data
        return row

    with patch.object(runpacks, "build", build):
        runpacks.collect(kit, target, seed, san, PROGRAMS)


def results(parent=HERE, verbose=False):
    first = None
    samples = defaultdict(list)
    for folder,seed in zip(native.SERIES,SEEDS,strict=True):
        here = parent/folder
        stats = runpacks.replay(here,seed,PROGRAMS,verbose=verbose)
        ids = {}
        for row in native.read(here/"builds.csv"):
            if row["mode"] == "b4":
                ids[row["task"],int(row["idx"])] = row["binary"]
        if first is None:
            first = ids
        assert first == ids
        for key,(ratio,peak) in stats.items():
            mode,task,_,ref,order = key
            if mode == "c" and not .95 <= ratio <= 1.05:
                print("noise",seed,task,order,ratio)
        for row in native.read(here/"timing.csv"):
            mode,t,idx = row["name"].split("_")
            if mode != "b4":
                continue
            binary = ids[t,int(idx)]
            group = (t,binary,seed,row["reference"].split("_")[0],row["order"])
            samples[group].append((int(row["ns_app"])/int(row["ns_c"]),
                                   int(row["flip"]),int(row["peak_app"])))
    score = {}
    for task,binary in sorted({(t,b) for (t,_),b in first.items()}):
        indices = [i for (t,i),v in first.items() if t==task and v==binary]
        base, strong = [], []
        for seed in SEEDS:
            for ref in runpacks.references("b4"):
                for order in native.ORDERS:
                    rows = samples[task,binary,seed,ref,order]
                    ratios,flip,peaks = zip(*rows)
                    assert 2*sum(flip) == len(rows) == native.ROUNDS*len(indices)
                    entry = median(ratios),max(peaks)
                    strong.append(entry)
                    if ref == "c":
                        base.append(entry)
                    if verbose:
                        split = [median(r for r,f,p in rows if f==v) for v in (0,1)]
                        print("pooled",task,binary[:12],seed,ref,order,len(rows),
                              *(f"{v:.6f}" for v in (*quantiles(ratios,method="inclusive"),*split)),
                              sum(v<1 for v in ratios),max(peaks))
        assert (len(base),len(strong)) == (4,12)
        outcome = [tuple(map(max,zip(*block))) for block in (base,strong)]
        print(task,binary[:12],indices,*outcome)
        for i in indices:
            score[task,i] = outcome
    return score


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--kit",type=Path)
    p.add_argument("--new",type=Path)
    p.add_argument("--sanitize",action="store_true")
    p.add_argument("--second",action="store_true")
    p.add_argument("--parent",type=Path,default=HERE)
    p.add_argument("--details",action="store_true")
    a=p.parse_args()
    if (not __debug__ or bool(a.kit) != bool(a.new or a.sanitize)
            or (a.sanitize and (a.new or a.second)) or (a.second and not a.new)):
        p.error("keep assertions, pair --kit with --new [--second] or --sanitize")
    verify()
    if a.kit:
        if a.new and a.new.exists():
            p.error("need fresh output directory")
        collect(a.kit.resolve(),a.new,a.sanitize,SEEDS[a.second])
    else:
        results(a.parent,a.details)
