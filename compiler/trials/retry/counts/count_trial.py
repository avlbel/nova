"""One-variable repeat of the classifier matrix with counted increments in place of tables."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from transition import HERE, choose, passing

CLASSIFY = HERE.parent/"classify"
sys.path.insert(0,str(CLASSIFY))
import controls as base
import timing as matrix
from controls import old, digest

EXTRA = "count","count_root"
NOVA = old.NOVA+EXTRA
ALL = tuple(dict(zip(base.EXTRA,EXTRA)).get(n,n) for n in base.ALL)
SEEDS = 30111,30112
ROUNDS = 96


def sources():
    raw,plans,exports = old.sources()
    text = (old.HERE/"profile.nova").read_text()
    c = passing.Compiler(text,opt_ranges=True)
    stock = c.build(library=True)
    assert raw["stock"].startswith(stock)
    for depth,name in enumerate(EXTRA):
        code,plan = choose(c,stock,"scan",levels=depth)
        info = plan["scan"]["step"]
        assert info["removed"]==12 and info["functions"]==dict(step=8,extend_word=2,finish_line=2)
        assert info["levels"]==depth and info["fields"]==3 and info["copies"]==0
        plans[name] = plan
        raw[name] = code+raw["stock"][len(stock):]
    for name,file in (("zig","profile.zig"),("blood","profile.blood"),("condition","condition.c")):
        raw[name] = (CLASSIFY/file).read_text()
    assert set(raw)==set(ALL)
    return raw,plans,exports


def checked():
    rows = (HERE/"checked.jsonl").read_text().splitlines()
    past = (CLASSIFY/"checked.jsonl").read_text().splitlines()
    common = set(ALL)-set(EXTRA)
    retain = lambda seq:[row for row in seq if json.loads(row)["name"] in common]
    assert len(rows)==len(past)==50 and retain(rows)==retain(past) and len(retain(rows))==42
    with patch.object(base,"HERE",HERE):
        raw,refs = base.checked()
    for cc in base.CC:
        for new,prior in matrix.DIRECT.items():
            assert refs[cc,new]["object"]!=refs[cc,prior]["object"]
    return raw,refs


def frozen():
    paths = {f:(CLASSIFY/f).read_bytes() for f in base.BLOOD}
    paths.update({f:(old.HERE/f).read_bytes() for f in ("driver.c","goose_adapter.c","fingerprints.json")})
    paths["driver_blood"] = base.driver_text("blood").encode()
    for name in ("checked.jsonl","boundaries.jsonl","audit.json"):
        paths[name] = (HERE/name).read_bytes()
    return {f:digest(b) for f,b in paths.items()}


def schedule(seed):
    groups = matrix.groups()
    rng = Random(seed)
    for first in range(0,ROUNDS,8):
        orders = {}
        for key in groups:
            orders[key] = ["AB","BA"]*4
            rng.shuffle(orders[key])
        for offset in range(8):
            rng.shuffle(groups)
            for k in groups:
                yield seed,first+offset,*k,orders[k][offset]


def builds(folder,seed):
    rows = list(old.table(folder/f"builds-{seed}.csv"))
    result = {(r["cc"],r["name"]):tuple(r[f] for f in ("source","object","sha","bytes","text"))
              for r in rows if r["name"] in ALL}
    assert len(rows)==28 and all(int(r["seed"])==seed for r in rows)
    return result


@contextmanager
def study():
    past = builds(CLASSIFY/"runs",29251)
    assert len(past)==24 and past==builds(CLASSIFY/"runs",29252)

    def build(root,cc,n,unit):
        row = base.build(root,cc,n,unit)
        if (cc,n) in past:
            assert tuple(str(row.get(f,"")) for f in ("source","object","sha","bytes","text"))==past[cc,n]
        return row

    arms = dict(ALL=ALL,NOVA=NOVA,EXTRA=EXTRA)
    with patch.multiple(base,**arms,sources=sources), patch.multiple(
            matrix,**arms,DIRECT=dict(zip(EXTRA,("carry","carry_root"))),HERE=HERE,
            ROUNDS=ROUNDS,SEEDS=SEEDS,build=build,checked=checked,frozen=frozen), patch.multiple(
            matrix.original,schedule=schedule,ROUNDS=ROUNDS):
        yield past


def replay(folder,past):
    meta,prior = [json.loads((d/"env.json").read_text()) for d in (folder,CLASSIFY/"runs")]
    for field in ("tools","affinity","host","cpu"):
        assert meta[field]==prior[field]
    a,b = (builds(folder,s) for s in SEEDS)
    assert a==b and len(a)==28 and all(a[k]==v for k,v in past.items())
    result = matrix.report(folder)
    assert all(r["stable"] for r in result["cells"])
    return result


def main():
    parser = ArgumentParser()
    parser.add_argument("--runs",type=Path,default=HERE/"runs")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--validate",action="store_true")
    action.add_argument("--measure",type=Path)
    action.add_argument("--out",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with study() as past:
        if args.validate:
            base.validate()
            return
        if args.measure:
            matrix.measure(args.measure)
            return
        result = replay(args.runs,past)
        with TemporaryDirectory() as work:
            folder = args.out or Path(work)/"score"
            folder.mkdir()
            for k,rows in result.items():
                dest = folder/(k+".csv")
                old.save_csv(dest,rows)
                if not args.out:
                    assert dest.read_bytes()==(HERE/"score"/dest.name).read_bytes()
            print((folder/"gates.csv").read_text(),end="")


if __name__=="__main__":
    main()
