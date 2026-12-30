"""Use the dispatch matrix, retaining count_root and fold as the paired references."""
from contextlib import contextmanager
from unittest.mock import patch

from guarded import HERE, MODES, choose, passing, g
import group_trial as prev
from group_trial import base, old, ct

GROUP = prev.HERE
SEEDS = 30141,30142
ROUNDS = 144
NOVA = ("stock","count_root","fold",*MODES)
ALL = (*base.MANUAL,*NOVA,"cpp","rust","goose","zig","blood")
DIRECT = (("fold","expanded"),("expanded","inner"),("inner","select"),
          ("fold","select"),("count_root","select"))


def sources():
    raw,plans,exports = ct.sources()
    raw = {n:s for n,s in raw.items() if n in ALL}
    plans = {n:p for n,p in plans.items() if n in NOVA}
    source = (old.HERE/"profile.nova").read_text()
    c = passing.Compiler(source,opt_ranges=True)
    lib = c.build(library=True)
    assert raw["stock"].startswith(lib)
    for n in ("fold",*MODES):
        unit,plan = (g.choose if n=="fold" else choose)(c,lib,"scan",n)
        info = plan["scan"]["step"]
        assert info["levels"]==1 and info["fields"]==3 and info["copies"]==0
        if n!="fold":
            assert info["expanded_calls"]==["extend_word","clear_word","finish_word"]
            assert info["tail_checks"]==4 and info["root_checks"]==2
        plans[n] = plan
        raw[n] = unit+raw["stock"][len(lib):]
    assert set(raw)==set(ALL)
    return raw,plans,exports


def decisions(cells,costs):
    for cc in base.CC:
        rows = [r for r in cells if r["cc"]==cc]
        controls = [r for r in rows if r["name"]=="inplace"]
        def vs(*names):
            return [r for r in rows if r["name"]=="select" and r["base"] in names]
        direct = vs("fold","count_root")
        price = [r for r in costs if r["cc"]==cc and r["name"]=="select"]
        assert len(controls)==len(vs("inner"))==4 and len(direct)==len(vs(*old.MANUAL))==8
        assert len(price)==2 and len(vs(*base.MANUAL))==12
        rules = dict(controls=all(.95<=r["ratio"]<=1.05 for r in controls),
                     memory=all(not r["unknown"] and 0<r["peak"]<=32768 for r in rows),
                     effect=all(r["ratio"]<=(.90 if r["part"]=="shuffle" else 1.05) for r in direct),
                     inner=all(r["ratio"]<=1.05 for r in vs("inner")),
                     manual=all(r["ratio"]<=1.10 for r in vs(*old.MANUAL)),
                     stock=all(r["versus_stock"]<=.5 for r in vs(*base.MANUAL)),
                     build=all(r["ratio"]<=2 for r in price),
                     size=all(r["size"]<=1.5 for r in price))
        yield dict(cc=cc,**rules,passed=all(rules.values()))


@contextmanager
def study():
    with patch.object(ct,"ROUNDS",ROUNDS), patch.multiple(
            prev,HERE=HERE,COUNTS=GROUP,PRIOR_SEEDS=prev.SEEDS,PRIOR_ALL=prev.ALL,
            SEEDS=SEEDS,ALL=ALL,NOVA=NOVA,MODES=MODES,DIRECT=DIRECT,REQUIRE_CHANGE=DIRECT[-2:],
            sources=sources,decisions=decisions):
        yield


if __name__=="__main__":
    with study():
        prev.main()
