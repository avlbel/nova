"""Test full arrays, public value calls and first traps after changing the initializer."""
from itertools import product
import json
from pathlib import Path
import signal
import struct
import subprocess as sp
from tempfile import TemporaryDirectory

from transition import emit, passing
from count_trial import old, base, sources, EXTRA, digest
from boundaries import inputs, words, MAX
from check_public import verify, FIELDS


def invoke(wd,feed):
    return sp.run([wd/"exec"],input=feed,cwd=wd,capture_output=True,timeout=60,env=old.CHECK_ENV)


def library(unit):
    return unit.split("\nvoid profile(",1)[0]


def altered(text,adapter,depth,candidate):
    # Both maximal fields are reachable on LF. A non-LF still hits bytes first.
    edit = text.replace("bytes: 0, lines: 0",f"bytes: {MAX}, lines: {MAX}")
    assert text!=edit
    if candidate:
        code,plan = emit(edit,"scan",levels=depth)
        info = plan["scan"]["step"]
        assert info["removed"]==10 and {"bytes","lines"}.isdisjoint(info["sites"])
    else:
        code,plan = passing.emit(edit,"scan",levels=depth)
        assert plan
    return code+adapter


def check_owner(cc,san,code):
    with TemporaryDirectory() as work:
        wd = Path(work)
        old.build(wd,cc,"carry",code,san=san,verify=True)
        p = invoke(wd,struct.pack("<Q",0))
        result = struct.pack("<16Q",MAX,MAX,*([0]*14))
        expected = struct.pack("<Q",1)+result*4
        assert (p.returncode,p.stdout,p.stderr)==(0,expected,b"")
        for value in (10,MAX):
            p = invoke(wd,struct.pack("<QQ",1,value))
            assert (p.returncode,p.stdout,p.stderr)==(-signal.SIGABRT,b"",b"64:15: Nova trap: overflow\n")
    return dict(empty=digest(expected),traps=2,first="64:15")


def main():
    raw,_,_ = sources()
    feed,reply = inputs()
    count = sum(1 for _ in words())
    assert count==987 and len(FIELDS)==16
    text = (old.HERE/"profile.nova").read_text()
    adapter = raw["stock"][len(library(raw["stock"])):]
    public = owner = None
    for cc,name,san in product(base.CC,("carry","carry_root",*EXTRA),(False,True)):
        with TemporaryDirectory() as work:
            wd = Path(work)
            old.build(wd,cc,"carry",raw[name],san=san,verify=True)
            p = invoke(wd,feed)
            assert not p.returncode and not p.stderr and p.stdout==reply,(name,p.stderr[:500])
        result = verify(library(raw[name]),cc,san)
        changed = altered(text,adapter,int(name.endswith("_root")),name in EXTRA)
        first = check_owner(cc,san,changed)
        assert (result["cases"],result["ok"],result["traps"],result["sites"])==(52,25,27,12)
        if public is None:
            public,owner = result,first
        assert result==public and first==owner
        print(json.dumps(dict(cc=cc,name=name,san=san,source=digest(raw[name].encode()),
                              cases=count,feed=digest(feed),reply=digest(reply),public=result,
                              altered=digest(changed.encode()),owner=first),sort_keys=True),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
