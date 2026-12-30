"""Repeat the external control series without mixing it with the direct comparisons."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bound_meter as meter
import bound_score
import compare

x = compare.x
ARMS = ("inplace","value","word","bound",*x.other.OTHERS)
SEEDS = 29265,29266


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
    with TemporaryDirectory() as work:
        bound_score.process(args.checks,args.runs,args.timings,Path(work)/"check")
    refs = meter.reference(args.checks)
    with meter.study(), patch.multiple(x,ARMS=ARMS,SEEDS=SEEDS), patch.object(
            x.speed,"SEEDS",meter.SEEDS), patch.object(x.bench,"build",compare.check_build):
        raw = dict(compare.sources(refs,control="word"))
        if args.measure:
            x.measure(args.measure,args.folder,raw)
        elif args.out:
            cells = x.verify(args.folder,raw,refs,args.timings)
            assert len(cells)==320 and sum(len(list(x.schedule(s))) for s in SEEDS)==7680
            summary = list(x.summary(cells))
            args.out.mkdir()
            meter.save_csv(args.out/"cells.csv",cells)
            meter.save_csv(args.out/"summary.csv",summary)
        else:
            print(len(raw),"sources")


if __name__=="__main__":
    main()
