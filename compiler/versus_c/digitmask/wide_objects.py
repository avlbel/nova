"""Reissue and compare the width controls with both original applications."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

import footprint
import wide
from cases import save


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new",type=Path)
    p.add_argument("--root",type=Path,default=wide.ROOT)
    args = p.parse_args()
    if not __debug__ or args.new and args.new.exists():
        p.error("keep assertions, use a fresh path")
    dirs = ("first","repeat")
    seeds = wide.timing.SEEDS
    with wide.timing.experiment():
        previous = [wide.rt.replay(wide.candidate.ROOT/n,s) for n,s in zip(dirs,seeds,strict=True)]
    with wide.experiment(), patch.object(footprint,"timing",wide):
        runs = [wide.rt.replay(args.root/n,s) for n,s in zip(dirs,seeds,strict=True)]
        for (host,old,_),(machine,new,_) in zip(previous,runs,strict=True):
            assert host==machine
            for key,row in old.items():
                if key[2] in ("c","mask"):
                    for field in ("source","unit","object_hash","binary"):
                        assert row[field]==new[key][field]
        data = footprint.collect() if args.new else json.loads((args.root/"instructions.json").read_text())
        footprint.check(data,runs)
        if args.new:
            save(args.new,data)
