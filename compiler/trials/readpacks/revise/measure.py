"""Use the #368 measurements with this trial's packages, seeds and seal."""
from argparse import ArgumentParser
from pathlib import Path
from unittest.mock import patch
from revision import HERE
from seal import SEEDS, verify
import speed as engine

PROGRAMS = HERE/"programs.json"


def results(parent=HERE,verbose=False):
    with patch.object(engine,"SEEDS",SEEDS), patch.object(engine,"PROGRAMS",PROGRAMS):
        return engine.results(parent,verbose)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--kit",type=Path)
    parser.add_argument("--new",type=Path)
    parser.add_argument("--sanitize",action="store_true")
    parser.add_argument("--second",action="store_true")
    parser.add_argument("--parent",type=Path,default=HERE)
    parser.add_argument("--details",action="store_true")
    args = parser.parse_args()
    if (not __debug__ or bool(args.kit)!=bool(args.new or args.sanitize)
            or (args.sanitize and (args.new or args.second)) or (args.second and not args.new)):
        parser.error("keep assertions, pair --kit with --new [--second] or --sanitize")
    verify()
    if not args.kit:
        results(args.parent,args.details)
    else:
        if args.new and args.new.exists():
            parser.error("use a new folder for measurements")
        with patch.object(engine,"PROGRAMS",PROGRAMS):
            engine.collect(args.kit.resolve(),args.new,args.sanitize,SEEDS[args.second])


if __name__=="__main__":
    main()
