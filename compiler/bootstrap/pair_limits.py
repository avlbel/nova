"""Independent statement and expression limits of the two-owner profile."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dual_order import python_error
from pair_check import check
from series_replay import batch,TAGS


def cases():
    owner = "var a=Array<usize>()\n"
    second = "var b=Array<usize>()\n"
    for m in (1,2):
        for size in (255,256,257):
            n = size-m
            # A loop with a break contributes two statements and zero expressions.
            blocks = "loop {break}\n"*(n//2)
            end = "return\n"*(n%2)
            # One binary add has three expression nodes. Give every local a unique name.
            expr = "".join(f"let v{i}:usize=1+1\n" for i in range(n//3))
            expr += "".join(f"let w{i}:usize=1\n" for i in range(n%3))
            for kind,body,tail in (("stmts",blocks,end),("nodes",expr,"")):
                for late in range(m):
                    code = owner+second*(m==2 and not late)+body+second*late+tail
                    text = "fn f(){\n"+code+"}\n"
                    yield f"{kind}-{size}-{m}-{late}",text,(m==1,True,m==1 or size<=256)
    for count in (0,3072):
        for bad in (False,True):
            body = "var i:usize=0\n"+"i=i+1\n"*count
            text = "fn f(){\n"+owner+second+body+"b.push("+("false" if bad else "i")+")\n}\n"
            yield f"push-{count}-{int(bad)}",text,(False,not bad,not bad and not count)
    yield "nested","fn f(x:bool){\n"+owner+"if x {\n"+second+"}\n}\n",(False,False,False)


def audit(first,kits,root):
    cases_list = list(cases())
    assert len(cases_list)==23
    paths = []
    for i,(name,text,expected) in enumerate(cases_list):
        p = root/str(i)
        p.write_text(text)
        py = python_error(text.encode())[0]
        assert py==("E_TYPE" if "false" in text else "ok"),(name,py)
        paths.append(p)
    for side,(folder,key) in enumerate(((first,"A"),(first,"B"),(kits,"B"))):
        checks = [folder/(key+post)/tag for post in ("","-plain") for tag in TAGS]
        replies = []
        for i,(name,text,expected) in enumerate(cases_list):
            answer,body = check(checks[0],text.encode())
            assert bool(body)==expected[side],(side,name,answer)
            if not body:
                assert json.loads(answer)["error"]==dict(
                    code="B4_PROFILE",reason="body",pos="1:4",span=[3,4])
            replies.append(answer)
            print(side,name,int(bool(body)),sha256(text.encode()).hexdigest(),
                  sha256(body).hexdigest())
            for kit in checks[1:]:
                assert check(kit,text.encode())==(answer,body)
        for i in range(0,len(paths),16):
            assert batch([k/"check-series" for k in checks],
                         root,paths[i:i+16],brief=True)==replies[i:i+16]


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("first",type=Path)
    p.add_argument("kits",type=Path)
    a = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        audit(a.first.resolve(),a.kits.resolve(),Path(work))
