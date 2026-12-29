"""Expose hidden errors without losing dependencies and audit the cross-compiler limits."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dual_order import checks, digest, python_error, unpack
from front_audit import SAVED, TAGS, row_bytes, samples
from front_cases import _scalar, _owner, _transition
from loan_kits import manifest


def reveal():
    for _,label,raw,_ in samples():
        if "-two-" not in label:
            continue
        i = raw.index(b"x[t(&mut x,0)]")
        newline = b"\r\n" if b"\r\n" in raw else b"\n"
        j = raw.index(newline,i)
        src = raw[:i]+b"let v=t(&mut x,0)"+newline+b"let w=t(&mut x,0)"+raw[j:]
        assert src.count(newline) == src.count(b"\n") == raw.count(b"\n")+1
        assert src.count(b"t(&mut x,") == raw.count(b"t(&mut x,")
        start = src.index(b"x[t(&mut x,0)]",i)
        left = src.index(b"&",start)
        right = src.index(b",x",src.index(b"=",start))+1
        move = label.endswith("-move-move")
        yield label,src,(left,right if move else left)


def edges():
    t = _transition()
    a = _scalar("a","b()")
    b = _scalar("b","0")
    bad = _scalar("b","false")
    for form in ("x.len","x[0]"):
        lhs = "x[t(&mut x,0)]"
        both = lhs+"=t(&mut x,"+form+")"
        f = _owner(both)
        for label,text in (
                ("digits", t+f.replace("x","x17")+a+b),
                ("paren", t+_owner(lhs+"=t(&mut (x),("+form+"))")+a+b),
                ("local", t+"fn f(){\nvar x=Array<usize>()\n"+both+"\n}\n"+a+b),
                ("unrelated", t+_owner(both,before="let b=0\n")+a+b),
                ("shadow", t+_owner(both,after="let b=0\nlet y=b()\n")+bad),
                ("call-group", t+_owner(both,after="let b=0\nlet y=(b)()\n")+bad),
                ("forward-arg", t+_owner(both,after="let y=t(&mut x,b())\n")+bad),
                ("signature",t+f+a+"fn b(p:Missing)->usize{return 0}\n"),
                ("syntax",t+f+a+"fn b()->usize{return } }\n"),
                ("recursive", t+f+a+_scalar("b","a()"))):
            yield form+"-"+label,text.encode(),None


def data():
    yield from reveal()
    yield from edges()


def record(roots):
    rows = list(data())
    replies = []
    with TemporaryDirectory() as work:
        for folder,file in zip(roots,("stock","prefix"),strict=True):
            tools = json.loads((SAVED/(file+".json")).read_text())["tools"]
            standard = None
            for tag in TAGS:
                kit = folder/tag
                assert manifest(kit)=={k:v for k,v in tools[tag].items() if k!="trace"}
                lines = checks(kit,[("edge",*r) for r in rows],Path(work))
                assert all(line!=b"0\n" for line in lines)
                if standard is None:
                    standard = lines
                assert standard == lines
            replies.append(standard)
    return [[label,digest(raw),json.loads(a),json.loads(b)]
            for (label,raw,_),a,b in zip(rows,*replies,strict=True)]


def tabulate(log):
    stats = Counter()
    for (label,raw,marks),(name,sha,a,b) in zip(data(),log,strict=True):
        assert (name,sha)==(label,digest(raw))
        py = python_error(raw)
        assert a["code"]==b["code"] and a["reason"]==b["reason"] and py[0]!="ok"
        for reply in (a,b):
            if reply["pos"] != "EOF":
                unpack(raw,(json.dumps(reply,separators=(",",":"))+"\n").encode())
        if a!=b:
            assert b["code"]=="B4_BORROW" and py==("E_BORROW",b["pos"])
            lo,hi = b["span"]
            assert raw[lo:hi]==(b"x17" if label.endswith("-digits") else b"x")
            assert b"=" in raw[a["span"][1]:lo]
        if marks:
            assert a["span"]==[marks[0],marks[0]+1] and b["span"]==[marks[1],marks[1]+1]
            stats["revealed"] += 1
            stats["revealed-move"] += a!=b
        else:
            stats["extra"] += 1
            stats["extra-move"] += a!=b
        print(name,a["code"],a["pos"],b["pos"],*py)
    assert stats["revealed"]==16 and stats["revealed-move"]==4 and stats["extra"]==20
    print(dict(stats))


def overview():
    rows = samples()
    for file in ("stock","prefix"):
        records = json.loads((SAVED/(file+".json")).read_text())["records"]
        for group in ("old","new"):
            counts = Counter()
            for (g,_,raw,_),r in zip(rows,records,strict=True):
                if g==group:
                    answer = unpack(raw,row_bytes(r))
                    code, pos = python_error(raw)
                    counts[answer["code"],code,answer["pos"]==pos]+=1
            for key,n in sorted(counts.items()):
                print(file,group,*key,n)
    print("distinct inputs",len({r[2] for r in rows}))
    print("distinct moves",len({r[2] for r in rows if r[3]=="move"}))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("--kits",type=Path,nargs=2)
    p.add_argument("--new",type=Path)
    opt = p.parse_args()
    if not __debug__ or bool(opt.kits)!=bool(opt.new):
        p.error("keep assertions, pair --new with --kits")
    if opt.new:
        with opt.new.open("x") as stream:
            json.dump(record(opt.kits),stream,indent=1)
            stream.write("\n")
    tabulate(json.loads((opt.new or SAVED/"edge.json").read_text()))
    overview()
