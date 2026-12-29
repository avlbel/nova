"""Independent four-way builds and adjacent execution controls for the ordinary fallback."""
from itertools import product
from pathlib import Path
from random import Random
from unittest.mock import patch

from plain import ARMS, NAME, augmented, p, refs, source

COMPILE = 29205, 29206
SEEDS = 29207, 29208
BASIC = ("inplace","value","carry","carry_fast",NAME)
PAIRS = (("inplace","inplace"), *((a,NAME) for a in BASIC[:-1]))


def keys():
    return list(product(("batch",),p.CC,range(6),BASIC))


def orders(seed):
    rng = Random(seed)
    names = list(ARMS[2:])
    rng.shuffle(names)
    groups = list(product(p.CC,range(6)))
    for i in range(4):
        rng.shuffle(groups)
        for group,(cc,b) in enumerate(groups):
            for position,k in enumerate((0,1,3,2)):
                yield seed,i,group,"batch",cc,b,names[(k+i+b+p.CC.index(cc))%4],position


def schedule(seed):
    groups = [("batch",cc,b,part,a,n) for cc,b,part,(a,n) in
              product(p.CC,range(6),p.bench.PARTS,PAIRS)]
    rng = Random(seed)
    order = {}
    for g in groups:
        order[g] = ["AB","BA"]*12
        rng.shuffle(order[g])
    for i in range(24):
        rng.shuffle(groups)
        for g in groups:
            yield seed,i,*g,order[g][i]


def run():
    data = augmented()
    from argparse import ArgumentParser
    parser = ArgumentParser()
    parser.add_argument("checks", type=Path)
    opt = parser.add_mutually_exclusive_group(required=True)
    opt.add_argument("--cost",type=Path)
    opt.add_argument("--time",nargs=2,type=Path,metavar=("VECTORS","DEST"))
    args = parser.parse_args()
    if not __debug__ or p.os.sched_getaffinity(0)!={0}:
        parser.error("keep assertions, use taskset -c 0")
    database = refs(args.checks,data)
    folder = args.cost or args.time[1]
    folder.mkdir()
    meta = p.build_cost.environment()
    meta["start"] = p.bench.stamp()
    with patch.multiple(p, texts=lambda:data, orders=orders, keys=keys, source=source,
                        COMPILE=COMPILE, SEEDS=SEEDS, schedule=schedule):
        if args.cost:
            p.costs(folder,database)
        else:
            p.runtime(folder,database,args.time[0])
    meta["end"] = p.bench.stamp()
    (folder/"env.json").write_text(p.json.dumps(meta,sort_keys=True,indent=1)+"\n")


if __name__=="__main__":
    with p.study():
        run()
