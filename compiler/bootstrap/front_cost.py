"""Price the isolated prefix check. Keep the original scheduler, meter, and cutoffs."""
from argparse import ArgumentParser
import json
from pathlib import Path
from unittest.mock import patch

import dual_cost as bench
from dual_order import dumps, python_error
from front_audit import SAVED, audit, samples

BASE = "cc874ae017f1c914a9135ff26127cbc7f3fecdd4"
SEEDS = {"first":29141, "repeat":29142}
SELECT = {"length":"len-lf-suffix-valid","index":"index-crlf-suffix-bad",
          "later":"len-lf-after-bad","limit":"index-lf-two-move-keep"}


def records():
    return [json.loads((SAVED/name).read_text()) for name in ("stock.json","prefix.json")]


def extra():
    programs, data = samples(), records()
    write = bench_original()["write"]
    items = {"write":write}
    for name, label in SELECT.items():
        i, = [j for j,r in enumerate(programs) if r[1]==label]
        raw = programs[i][2]
        assert len(raw) <= 1024
        a,b = [(dumps(doc["records"][i][3])+"\n").encode() for doc in data]
        if name=="later":
            assert a==b and python_error(raw)[0]=="E_TYPE"
        else:
            bench.validate_move(raw,a,b,python_error(raw))
        items[name] = raw,a,b
    raw = items["length"][0].replace(bench.B.encode(), b"x.push(0)\n"*3072+bench.B.encode())
    assert len(raw)>1024 and raw.count(b"x.push(0)")==3072
    src = raw.decode()
    left = bench.message(src,src.index("&mut x,0"))
    right = bench.message(src,src.index("x.len"))
    bench.validate_move(raw,left,right,python_error(raw))
    items["tail"] = raw,left,right
    assert tuple(items)==bench.SINGLE
    return items


bench_original = bench.extra
original_identity = bench.identity


def identity(revision):
    # The original identity routine binds the success corpus, compiler tree,
    # seed revision and current extra() inputs. Only the two kits have changed.
    info = original_identity(revision)
    for side,doc in zip("AB", records(),strict=True):
        for tag,tools in doc["tools"].items():
            info["builds"][tag][side] = {k:v for k,v in tools.items() if k!="trace"}
    return info


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--new",type=Path)
    p.add_argument("--kits",type=Path,nargs=2)
    p.add_argument("--details",action="store_true")
    p.add_argument("--parent",type=Path)
    args = p.parse_args()
    if not __debug__ or bool(args.new)!=bool(args.kits) or args.new and args.parent:
        p.error("keep assertions, pair --new with --kits STOCK PREFIX or specify --parent alone")
    audit(samples(),*records())
    with patch.multiple(bench, BASE=BASE, SEEDS=SEEDS, extra=extra, identity=identity):
        if args.new:
            if args.new.resolve().is_relative_to(bench.HERE.parents[1]):
                p.error("choose a fresh destination outside the checkout")
            args.new.mkdir()
            for label, seed in SEEDS.items():
                bench.collect(args.new/label,args.kits,seed)
        bench.report(args.new or args.parent or SAVED.parent/"front-cost",args.details)
