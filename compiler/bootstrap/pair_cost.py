"""Replay the three compiler commands on previous successes and two-owner refusals."""
from argparse import ArgumentParser
import json
from pathlib import Path
from unittest.mock import patch

import dual_cost as bench
from dual_order import dumps
from pair_check import MINI
from pair_stage import known

HERE = Path(__file__).resolve().parent
BASE = "5b95efe8a2ce094a342618397e50fac053fc0a94"
SEEDS = {"first":29231,"repeat":29232}
original_extra, original_identity = bench.extra, bench.identity


def extra():
    items = {"write":original_extra()["write"]}
    for key,name in zip(bench.SINGLE[1:-1],("type-two","order-two","loan-two","no-inner"),strict=True):
        raw = (MINI/(name+".txt")).read_bytes()
        pos = raw.index(b"fn f(")+3
        loc = str(raw[:pos].count(b"\n")+1)+":4"
        err = dict(code="B4_PROFILE",reason="body",pos=loc,span=[pos,pos+1])
        message = (dumps(err)+"\n").encode()
        items[key] = raw,message,message
    raw,a,b = items["length"]
    items["tail"] = raw.replace(b"a[false]",b"var i:usize=0\n"+b"i=i+1\n"*3072+b"a[false]"),a,b
    assert tuple(items)==bench.SINGLE
    return items


def identity(revision, *, bounded=False):
    refs = original_identity(revision)
    name = "bounded" if bounded else "kits"
    stages = json.loads((HERE/"pair-results"/(name+".json")).read_bytes())
    for tag in bench.TAGS:
        row, = [r for r in stages if r["tag"]==tag and r["shrink"]]
        assert row["old"]==known(True,tag)
        refs["builds"][tag] = {"A":row["old"],"B":row["new"]}
    return refs


def main():
    p = ArgumentParser()
    p.add_argument("--new",type=Path)
    p.add_argument("--kits",type=Path,nargs=2)
    p.add_argument("--parent",type=Path)
    p.add_argument("--details",action="store_true")
    p.add_argument("--bounded",action="store_true")
    args = p.parse_args()
    if not __debug__ or bool(args.new)!=bool(args.kits) or args.new and args.parent:
        p.error("keep assertions, pair --new with --kits OLD NEW, or specify --parent alone")
    seeds = {"first":29233,"repeat":29234} if args.bounded else SEEDS
    default = "pair-bounded-cost" if args.bounded else "pair-cost"
    def reference(revision):
        return identity(revision,bounded=args.bounded)
    with patch.multiple(bench,BASE=BASE,SEEDS=seeds,extra=extra,identity=reference):
        if args.new:
            if args.new.resolve().is_relative_to(bench.HERE.parents[1]):
                p.error("choose a fresh destination outside the checkout")
            args.new.mkdir()
            for label,seed in seeds.items():
                bench.collect(args.new/label,args.kits,seed)
        bench.report(args.new or args.parent or HERE/default,args.details)


if __name__=="__main__":
    main()
