"""Only eagerly combine two proved total comparisons in the generated predicate."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

import guarded as g
import select_trial as s
import independent_tail
import select_limits
from assembly import inspect
from select_trial import base, old, HERE
from model import digest

NOVA = ("count_root","fold","inner","select","eager")
ALL = (*old.MANUAL,*NOVA)


class Eager(g.Suffix):
    def conjunction(self,outer,cond):
        return f"({outer}) & {cond}"


def emit(text,owner,mode):
    assert mode=="eager"
    c = g.passing.Compiler(text,opt_ranges=True)
    return g.choose(c,c.build(library=True),owner,"select",suffix=Eager)


def sources():
    raw,plans,exports = s.sources()
    text = (old.HERE/"profile.nova").read_text()
    lib = g.emit(text,"scan","select")[0]
    assert raw["select"].startswith(lib)
    code,plan = emit(text,"scan","eager")
    assert plan==plans["select"] and plan
    changed = 0
    for before,after in zip(lib.splitlines(keepends=True),code.splitlines(keepends=True),strict=True):
        if before==after:
            continue
        assert before.startswith("bool t") and before.count(" && ")==1
        assert before==after.replace(" & "," && ",1)
        changed += 1
    assert changed==5
    raw["eager"] = code+raw["select"][len(lib):]
    return raw,plans,exports


def validate():
    raw,_,exports = sources()
    feed,reply = base.cases()
    checks = []
    for cc in base.CC:
        with TemporaryDirectory() as work:
            wd = Path(work)
            for san in (False,True):
                with patch.object(old,"NOVA",NOVA):
                    data = old.build(wd,cc,"eager",raw["eager"],san=san,verify=True)
                p = sp.run([wd/"exec"],cwd=wd,input=feed,capture_output=True,env=old.CHECK_ENV,timeout=60)
                assert not p.returncode and not p.stderr and p.stdout==reply
                row = dict(cc=cc,san=san,cases=70,reply=digest(reply),source=data["source"])
                if not san:
                    assert data["exports"]==exports
                    row["asm"] = inspect(wd,cc,"eager",raw["eager"],data)
                checks.append(row)
    buf = StringIO()
    with patch.multiple(select_limits,emit=emit,sources=sources,MODES=("eager",)),redirect_stdout(buf):
        select_limits.main()
    limits = list(map(json.loads,buf.getvalue().splitlines()))
    previous = {(r["cc"],r["san"]):r for r in map(json.loads,(HERE/"boundaries.jsonl").read_text().splitlines())
                if r["name"]=="select"}
    assert len(limits)==4
    for row in limits:
        prior = previous[row["cc"],row["san"]]
        assert dict(prior,name="eager",source=digest(raw["eager"].encode()))==row
    example = independent_tail.check(emit,("eager",))
    other = json.loads((HERE/"audit.json").read_text())
    assert example==dict(other,builds=8,refusals=6)
    return dict(checks=checks,limits=limits,example=example)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print(json.dumps(validate(),sort_keys=True,indent=1))
