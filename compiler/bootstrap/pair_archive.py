"""Replay both B4 archives, accounting separately for the expanded project subset."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from array_replay import project,outputs
from dual_order import python_error
from itertools import islice
from reset_count_replay import inputs
from dual_order import dumps
from series_replay import encoded
from pair_check import check
from series_replay import HERE,batch

REV = "bb9093bd9d350cfcd715dc08401b18589e487cc9"
WORK = "compiler/bench01/work.nova"
LINES = "compiler/versus_c/study/lines.nova"


def material(rev):
    git = ["git","-C",HERE.parents[1]]
    paths = sp.check_output([*git,"ls-tree","-rz","--name-only",rev]).decode().split("\0")
    for path in paths:
        if path.endswith(".nova"):
            yield path,sp.check_output([*git,"cat-file","blob",rev+":"+path])


def corpus(before,after,work,items,label,allowed=None):
    seen = set()
    fingerprints = [sha256(),sha256()]
    accepted = [0,0]
    changes = set()
    for i,(name,raw) in enumerate(items):
        assert name not in seen
        seen.add(name)
        path = work/"source"
        path.write_bytes(raw)
        rows = []
        for j,kit in enumerate((before,after)):
            result,body = check(kit,raw)
            assert batch([kit/"check-series"],work,[path],brief=True)==[result]
            fingerprints[j].update(sha256(raw).digest()+result+sha256(body).digest())
            rows.append((result,body))
            accepted[j] += bool(body)
        (old,a),(new,b) = rows
        if old==new:
            assert a==b
            continue
        x,y = (json.loads(row)["error"] for row in (old,new))
        assert not a and x["code"]=="B4_PROFILE" and x["reason"]=="body"
        assert python_error(raw)==("ok",None),name
        if name==WORK:
            assert not b and x["pos"]=="44:4" and x["span"]==[765,769]
            assert y==dict(code="B4_PROFILE",reason="body",pos="62:4",span=[1123,1130])
        else:
            assert y is None and b
        print("delta",label,name,sha256(raw).hexdigest(),x,y,sha256(b).hexdigest(),flush=True)
        changes.add(name)
    if allowed is not None:
        assert changes==allowed,(label,changes)
    print("project",label,len(seen),*accepted,len(changes),*(s.hexdigest() for s in fingerprints),flush=True)


def replay(root,work,kind):
    owner = kind=="owner"
    name,post = ("owner-gcc","") if owner else ("counter-gcc","-plain")
    old,new = [root/(d+post)/name for d in ("A","B")]
    ref = HERE/("loan-action/archive.txt" if owner else "front-order/counter.txt")
    expected = [s.split() for s in ref.read_text().splitlines() if s[:1].isdigit()]
    assert len(expected)==6
    seen = set()
    total = before = after = 0
    revisions = {}
    for i,record in enumerate(expected):
        stream = enumerate(inputs(i))
        answers = [sha256(),sha256()]
        bodies = [sha256(),sha256()]
        count = unique = changes = 0
        ok = [0,0]
        while rows := list(islice(stream,16)):
            files = []
            for j,text in rows:
                path = work/str(j%16)
                path.write_bytes(text.encode())
                files.append(path)
            a,b = [batch([kit/"check-series"],work,files,brief=True) for kit in (old,new)]
            for (j,text),first,second in zip(rows,a,b,strict=True):
                count += 1
                raw = text.encode()
                h = sha256(raw).digest()
                saved = None
                for index,(kit,line) in enumerate(((old,first),(new,second))):
                    item = json.loads(line)
                    status = item["status"]
                    err = (dumps(item["error"])+"\n").encode() if status else b""
                    assert status in (0,2) and encoded(status,err)==line
                    issue = sha256(err).digest()
                    answers[index].update(h+bytes([status])+issue)
                    body = b""
                    if status==0:
                        ok[index] += 1
                        if not owner or h not in seen:
                            code,body,error = outputs(kit,raw)
                            assert code==0 and body and not error
                            if index==0:
                                saved = body
                            if index==1 and first==second:
                                assert body==saved
                    if not owner or body:
                        bodies[index].update(h+sha256(body).digest()+(b"" if owner else issue))
                if not json.loads(first)["status"] and h not in seen:
                    unique += 1
                    seen.add(h)
                if first!=second:
                    changes += 1
                    assert json.loads(first)["status"]==2
                    if h not in revisions:
                        python = python_error(raw)
                        previous,current = check(old,raw),check(new,raw)
                        assert first==previous[0] and second==current[0]
                        revisions[h] = (first,second)
                        print("delta",kind,i,j,h.hex(),python,first.strip(),second.strip(),
                              sha256(current[1]).hexdigest(),flush=True)
                        prior,now = (json.loads(row)["error"] for row in (first,second))
                        assert prior["code"]=="B4_PROFILE" and prior["reason"]=="body"
                        start,stop = prior["span"]
                        if now is None:
                            assert python==("ok",None) and current[1]
                            assert current[1].count(b"owner2=open_owner(")>=1
                            assert raw.count(b"Array<usize>")>=2
                            code = (new/"prefix.h").read_bytes()+current[1]
                            for cc in ("gcc","clang"):
                                sp.run([cc,"-std=c11","-pedantic-errors","-fsyntax-only","-x","c","-"],
                                       input=code,check=True,timeout=30)
                        else:
                            # An unsupported later function can be ill-typed.
                            # Independently validate the accepted prefix before it.
                            end = now["span"][0]
                            boundary = raw.rfind(b"fn ",0,end)
                            assert boundary>stop and not current[1]
                            assert python_error(raw[:boundary])==("ok",None)
                            assert raw[start:boundary].count(b"Array<usize>")>=2
                    assert revisions[h]==(first,second)
        records = []
        for n in (0,1):
            d,e = answers[n].hexdigest(),bodies[n].hexdigest()
            records.append([str(i),str(count),str(ok[n])]+([str(unique),d,e] if owner else [e,d]))
        assert records[0]==record,(records[0],record)
        print("group",i,count,*ok,changes,"decisions",*(a.hexdigest() for a in answers),
              "bodies",*(b.hexdigest() for b in bodies),flush=True)
        total += count
        before += ok[0]
        after += ok[1]
    assert (total,before)==(200575,5829 if owner else 5649)
    assert after==before+65
    assert sum(json.loads(b)["status"]==0 for a,b in revisions.values())==14
    assert len(revisions)==(91 if owner else 14)
    print("verified",total,before,after,len(seen),len(revisions))


def audit(root,work,kind):
    if kind=="owner":
        old,new = [root/d/"owner-gcc" for d in ("A","B")]
        corpus(old,new,work,project(),"historical",{WORK,LINES})
        replay(root,work,kind)
    elif kind=="counter":
        replay(root,work,kind)
    else:
        for post in ("","-plain"):
            for name in ("owner-gcc","counter-gcc"):
                old,new = [root/(d+post)/name for d in ("A","B")]
                corpus(old,new,work,material(REV),name+post,
                       {LINES} if post else {WORK,LINES})

if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("kits",type=Path)
    p.add_argument("kind",choices=("owner","counter","current"))
    if not __debug__:
        p.error("keep assertions")
    args = p.parse_args()
    with TemporaryDirectory() as work:
        audit(args.kits.resolve(),Path(work),args.kind)
