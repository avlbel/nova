"""Compare common-branch lowering with both single changes and the full manual matrix."""
from argparse import ArgumentParser
from contextlib import contextmanager
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from combined import HERE, MODES, choose, passing
import count_trial as ct
from count_trial import base, matrix, old, digest

COUNTS = ct.HERE
PRIOR_SEEDS = 30111,30112
PRIOR_ALL = ct.ALL
NOVA = ("stock","carry_root","count_root",*MODES)
ALL = (*base.MANUAL,*NOVA,"cpp","rust","goose","zig","blood")
SEEDS = 30131,30132
DIRECT = (("count_root","table"),("table","fold"),("count_root","fold"),
          ("compute","fold"),("count_root","compute"))


REQUIRE_CHANGE = DIRECT


def sources():
    raw,plans,exports = ct.sources()
    raw = {n:s for n,s in raw.items() if n in ALL}
    plans = {n:plan for n,plan in plans.items() if n in NOVA}
    source = (old.HERE/"profile.nova").read_text()
    c = passing.Compiler(source,opt_ranges=True)
    lib = c.build(library=True)
    assert raw["stock"].startswith(lib)
    for mode in MODES:
        unit,plan = choose(c,lib,"scan",mode)
        info = plan["scan"]["step"]
        assert info["fields_by_bit"]==["lower","upper","digits","underscores"]
        assert info["levels"]==1 and info["fields"]==3 and info["copies"]==0 and info["removed"]==12
        assert info["target"]=="extend_word" and info["above"]==0
        plans[mode] = plan
        raw[mode] = unit+raw["stock"][len(lib):]
    assert set(raw)==set(ALL)
    return raw,plans,exports


def groups():
    return [(cc,p,a,n) for cc,p in product(base.CC,matrix.PARTS)
            for a,n in [*((a,n) for n in ALL for a in (base.MANUAL if n in NOVA else ("inplace",))),
                        *DIRECT]]


def checked():
    rows = (HERE/"checked.jsonl").read_text().splitlines()
    past = (COUNTS/"checked.jsonl").read_text().splitlines()
    shared = set(ALL)-set(MODES)
    def common(seq):
        return [r for r in seq if json.loads(r)["name"] in shared]
    assert len(rows)==len(past)==50 and common(rows)==common(past) and len(common(rows))==38
    raw,plans,exports = sources()
    reply = digest(base.cases()[1])
    refs = {}
    for key,line in zip(base.keys(),rows,strict=True):
        cc,n,san = key
        row = json.loads(line)
        assert (row["cc"],row["name"],row["san"])==key
        assert row["source"]==digest(raw[n].encode()) and row["cases"]==70 and row["reply"]==reply
        if not san:
            refs[cc,n] = row
            if n in NOVA:
                assert row["plan"]==plans.get(n,{}) and row["exports"]==exports
                assert row["text"]>0 and row["rodata"]>=0 and len(row["object"])==64
    for a,n in REQUIRE_CHANGE:
        assert any(refs[cc,n]["object"]!=refs[cc,a]["object"] for cc in base.CC)
    return raw,refs


@contextmanager
def study():
    with patch.object(ct,"ALL",PRIOR_ALL):
        past = ct.builds(COUNTS/"runs",PRIOR_SEEDS[0])
        assert len(past)==28 and past==ct.builds(COUNTS/"runs",PRIOR_SEEDS[1])
    past = {k:v for k,v in past.items() if k[1] in ALL}
    assert len(past)==22
    def build(root,cc,n,unit):
        row = base.build(root,cc,n,unit)
        if (cc,n) in past:
            assert tuple(str(row.get(f,"")) for f in ("source","object","sha","bytes","text"))==past[cc,n]
        return row

    arms = dict(ALL=ALL,NOVA=NOVA,EXTRA=MODES)
    with patch.multiple(base,**arms,sources=sources), patch.multiple(
            matrix,**arms,HERE=HERE,ROUNDS=ct.ROUNDS,SEEDS=SEEDS,build=build,checked=checked,
            frozen=ct.frozen,groups=groups), patch.multiple(
            matrix.original,schedule=ct.schedule,ROUNDS=ct.ROUNDS), patch.object(ct,"HERE",HERE):
        yield past


def decisions(cells,costs):
    for n in ("fold","compute"):
        for cc in base.CC:
            rows = [r for r in cells if r["cc"]==cc]
            controls = [r for r in rows if r["name"]=="inplace"]
            group = [r for r in rows if r["name"]==n]
            def vs(*names):
                return [r for r in group if r["base"] in names]
            main = vs("count_root")
            tables = vs(*old.MANUAL)
            price = [r for r in costs if r["cc"]==cc and r["name"]==n]
            assert len(controls)==len(main)==4 and len(tables)==8 and len(price)==2
            assert len(vs("table"))==(4 if n=="fold" else 0)
            rules = dict(controls=all(.95<=r["ratio"]<=1.05 for r in controls),
                         memory=all(not r["unknown"] and 0<r["peak"]<=32768 for r in rows),
                         effect=all(r["ratio"]<=(.95 if r["part"]=="shuffle" else 1.05) for r in main),
                         vs_table=all(r["ratio"]<=1.05 for r in vs("table")),
                         manual=all(r["ratio"]<=1.10 for r in tables),
                         stock=all(r["versus_stock"]<=.50 for r in vs(*base.MANUAL)),
                         build=all(r["ratio"]<=2 for r in price),
                         size=all(r["size"]<=1.5 for r in price))
            passed = all(rules.values())
            if n!="fold":
                rules["vs_table"] = ""
            yield dict(name=n,cc=cc,**rules,passed=passed)


def replay(folder,past):
    meta,prior = [json.loads((d/"env.json").read_text()) for d in (folder,COUNTS/"runs")]
    for field in ("tools","affinity","host","cpu"):
        assert meta[field]==prior[field]
    assert meta["start"]<meta["end"] and meta["sources"]==ct.frozen()
    with patch.object(ct,"ALL",ALL):
        a,b = (ct.builds(folder,s) for s in SEEDS)
    assert a==b and len(a)==28 and all(a[k]==v for k,v in past.items())
    _,refs = checked()
    cells,costs = [],[]
    with matrix.experiment():
        for seed in SEEDS:
            _,rows,prices = matrix.original.observations(folder,seed,refs)
            for r in prices:
                r["rodata"] = refs[r["cc"],r["name"]]["rodata"]
            cells.extend(rows)
            costs.extend(prices)
    assert len(cells)==248 and len(costs)==24
    key = lambda r:(r["seed"],r["cc"],r["part"],r["base"])
    stock = {key(r):r["ratio"] for r in cells if r["name"]=="stock"}
    for r in cells:
        r["versus_stock"] = r["ratio"]/stock[key(r)] if r["base"] in base.MANUAL else None
    return dict(cells=cells,costs=costs,gates=list(decisions(cells,costs)))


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
