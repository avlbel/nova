"""Cross-check full outputs, observable traps in the private path and public calls."""
from itertools import product
import json
from pathlib import Path
import signal
import struct
from tempfile import TemporaryDirectory

from combined import emit, t, MODES
from group_trial import base, digest, old, sources, COUNTS
from limits import check_owner, invoke, library, inputs, MAX, verify


def owner(text,mode,adapter,cc,san):
    edit = text.replace("bytes: 0, lines: 0",f"bytes: {MAX}, lines: {MAX}")
    assert edit!=text
    code,plan = emit(edit,"scan",mode)
    assert plan["scan"]["step"]["removed"]==10
    return check_owner(cc,san,code+adapter)


def on_word(text,mode,adapter,cc,san,earlier):
    edit = text.replace("words: 0",f"words: {MAX}")
    if earlier:
        edit = edit.replace("lower: 0",f"lower: {MAX}")
    code,plan = emit(edit,"scan",mode)
    if earlier:
        # A non-proven increment forbids the entire group and stops before the helper.
        assert not plan and code==t.emit(edit,"scan",levels=1)[0]
    else:
        assert plan["scan"]["step"]["removed"]==11
    with TemporaryDirectory() as work:
        wd = Path(work)
        old.build(wd,cc,"carry",code+adapter,san=san,verify=True)
        pos = "71:19" if earlier else "30:36"
        p = invoke(wd,struct.pack("<QQ",1,97))
        assert (p.returncode,p.stdout,p.stderr)==(-signal.SIGABRT,b"",f"{pos}: Nova trap: overflow\n".encode())
        p = invoke(wd,struct.pack("<QQ",1,10))
        result = struct.pack("<16Q",1,1,0,0,0,1,MAX,0,0,0,0,0,MAX if earlier else 0,0,0,0)
        assert (p.returncode,p.stdout,p.stderr)==(0,struct.pack("<Q",1)+result*4,b"")
    return dict(pos=pos,changed=bool(plan),source=digest(code.encode()),reply=digest(result))


def main():
    raw = sources()[0]
    text = (old.HERE/"profile.nova").read_text()
    adapter = raw["stock"][len(library(raw["stock"])):]
    feed,reply = inputs()
    prior = [json.loads(row) for row in (COUNTS/"boundaries.jsonl").read_text().splitlines()]
    saved = {(r["cc"],r["san"]):r for r in prior if r["name"]=="count_root"}
    for mode,cc,san in product(MODES,base.CC,(False,True)):
        before = saved[cc,san]
        assert digest(raw["count_root"].encode())==before["source"]
        assert digest(feed)==before["feed"] and digest(reply)==before["reply"]
        with TemporaryDirectory() as work:
            wd = Path(work)
            old.build(wd,cc,"carry",raw[mode],san=san,verify=True)
            p = invoke(wd,feed)
            assert not p.returncode and not p.stderr and p.stdout==reply
        public = verify(library(raw[mode]),cc,san)
        first = owner(text,mode,adapter,cc,san)
        assert public==before["public"] and first==before["owner"]
        pair = [on_word(text,mode,adapter,cc,san,earlier) for earlier in (False,True)]
        print(json.dumps(dict(cc=cc,name=mode,san=san,source=digest(raw[mode].encode()),
                              cases=before["cases"],feed=digest(feed),reply=digest(reply),
                              public=public,owner=first,word=pair),sort_keys=True),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
