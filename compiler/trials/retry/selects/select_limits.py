"""Ordinary arrays and adversarial initial values, including the first observable fault."""
from itertools import product
import json
from pathlib import Path
import signal
import struct
from tempfile import TemporaryDirectory

from guarded import emit, g, MODES
from select_trial import base, old, sources, GROUP
from group_limits import digest, inputs, MAX, invoke, library, check_owner, verify
from model import FIELDS


def first(text,mode,cc,san,adapter):
    init = text.replace("bytes: 0, lines: 0",f"bytes: {MAX}, lines: {MAX}")
    code,plan = emit(init,"scan",mode)
    assert len(plan["scan"]["step"]["sites"])==10
    return check_owner(cc,san,code+adapter)


CASES = (
    (("words",),97,"30:36"),
    (("word_len",),97,"31:18"),
    (("words","lower"),97,"71:19"),
    (("blanks",),9,"86:45"),
    (("high",),MAX,"87:31"),
)


def late(text,cc,san,adapter,fields,word,site):
    src = text
    for name in fields:
        assert src.count(" "+name+": 0")==1
        src = src.replace(" "+name+": 0",f" {name}: {MAX}")
    code = g.emit(src,"scan","fold")[0]
    for mode in MODES:
        assert emit(src,"scan",mode)==(code,{})
    # All three refusals return identical C. Execute it once per build.
    with TemporaryDirectory() as work:
        wd = Path(work)
        old.build(wd,cc,"carry",code+adapter,san=san,verify=True)
        p = invoke(wd,struct.pack("<QQ",1,word))
        assert (p.returncode,p.stdout,p.stderr)==(-signal.SIGABRT,b"",f"{site}: Nova trap: overflow\n".encode())
        p = invoke(wd,struct.pack("<QQ",1,10))
        expected = dict.fromkeys(fields,MAX)
        expected.update(bytes=1,lines=1,empty_lines=1,word_len=0,last_word=expected.get("word_len",0))
        result = struct.pack("<16Q",*(expected.get(f,0) for f in FIELDS))
        assert (p.returncode,p.stdout,p.stderr)==(0,struct.pack("<Q",1)+result*4,b"")
    return dict(pos=site,source=digest(code.encode()),reply=digest(result))


def main():
    raw = sources()[0]
    text = (old.HERE/"profile.nova").read_text()
    adapter = raw["stock"][len(library(raw["stock"])):]
    feed,reply = inputs()
    prior = [json.loads(row) for row in (GROUP/"boundaries.jsonl").read_text().splitlines()]
    saved = {(r["cc"],r["san"]):r for r in prior if r["name"]=="fold"}
    for cc,san in product(base.CC,(False,True)):
        before = saved[cc,san]
        assert digest(raw["fold"].encode())==before["source"]
        assert digest(feed)==before["feed"] and digest(reply)==before["reply"]
        refusals = [late(text,cc,san,adapter,*case) for case in CASES]
        for mode in MODES:
            with TemporaryDirectory() as work:
                wd = Path(work)
                old.build(wd,cc,"carry",raw[mode],san=san,verify=True)
                p = invoke(wd,feed)
                assert not p.returncode and not p.stderr and p.stdout==reply
            public = verify(library(raw[mode]),cc,san)
            owner = first(text,mode,cc,san,adapter)
            assert public==before["public"] and owner==before["owner"]
            print(json.dumps(dict(cc=cc,name=mode,san=san,source=digest(raw[mode].encode()),
                                  cases=before["cases"],feed=digest(feed),reply=digest(reply),
                                  public=public,owner=owner,refusals=refusals),sort_keys=True),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
