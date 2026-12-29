"""Repeat the common-driver comparison on blocks 0 and 5, after the main series."""
from argparse import ArgumentParser
import json
from pathlib import Path
from unittest.mock import patch

import tail_meter as m
import time_controls as x

ARMS = ("inplace","value","base","join",*x.other.OTHERS)
SEEDS = 29215,29216


def sources(refs,*,control="base"):
    known = {}
    seen = set()
    for line in (x.HERE/"checked.jsonl").read_text().splitlines():
        b,t,n,cc,san,sha,replies = json.loads(line)
        key = t,cc,b,n
        assert (key,san) not in seen and isinstance(san,bool)
        seen.add((key,san))
        assert refs[t,cc,b,control]["replies"]==replies
        assert known.setdefault(key,sha)==sha
    assert seen=={(k,s) for k in x.keys() if k[-1] in x.other.OTHERS
                  for s in ((False,True) if k[-1] in x.other.INSTRUMENTED else (False,))}
    for key in x.keys():
        t,cc,b,n = key
        if n in x.other.OTHERS:
            raw = x.other.source(t,b,n)
            assert m.p.speed.digest(raw.encode())==known[key]
        else:
            raw = m.texts()[t,b,n]
            assert m.p.speed.digest(raw.encode())==refs[key]["source"]
        yield key, raw


def check_build(root,cc,n,raw):
    return m.p.compile_one(root,cc,n,raw)


def main():
    parser = ArgumentParser()
    for name in ("checks","runs","timings","folder"):
        parser.add_argument(name,type=Path)
    opt = parser.add_mutually_exclusive_group()
    opt.add_argument("--measure",type=Path,metavar="VECTORS")
    opt.add_argument("--out",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    from tail_score import execution, costs, environment
    refs = m.reference(args.checks)
    assert environment(args.runs)==environment(args.timings)
    costs(args.runs,refs)
    execution(args.timings,refs,m.prior())
    with patch.multiple(x,ARMS=ARMS,SEEDS=SEEDS), patch.object(x.speed,"SEEDS",m.SEEDS), \
         patch.object(x.bench,"build",check_build):
        raw = dict(sources(refs))
        if args.measure:
            x.measure(args.measure,args.folder,raw)
        elif args.out:
            cells = x.verify(args.folder,raw,refs,args.timings)
            n = sum(len(list(x.schedule(s))) for s in SEEDS)
            assert n==7680 and len(cells)==320
            summary = list(x.summary(cells))
            args.out.mkdir()
            m.save_csv(args.out/"cells.csv",cells)
            m.save_csv(args.out/"summary.csv",summary)
        else:
            print(len(raw),"sources")


if __name__=="__main__":
    main()
