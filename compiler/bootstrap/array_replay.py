"""Account for every changed B4 decision. Never execute a generated program."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import driver_check
import emit_check
import node_study
from series_replay import HERE, TAGS, batch, encoded
from subset import Compiler, Error

BASE="98da77062f48ee2bde0864f0296e8dcae849421b"
ACCEPT={"compiler/examples/v01/scores.nova",
        *("compiler/versus_c/llvm01/"+s+".nova" for s in ("owner","resize","stack_loop"))}
LIMITED="compiler/bench01/work.nova"


def project():
    git=["git","-C",HERE.parents[1]]
    names=sp.check_output([*git,"ls-tree","-rz","--name-only",BASE]).decode().split("\0")
    for n in names:
        if n.endswith(".nova"):
            yield n,sp.check_output([*git,"cat-file","blob",BASE+":"+n])


def outputs(kit, raw):
    p=sp.run([kit/"emit","--diagnostics=json"],input=raw,capture_output=True,timeout=30)
    assert p.returncode in (0,2) and bool(p.returncode)==bool(p.stderr) and not (p.stdout and p.stderr)
    return p.returncode,p.stdout,p.stderr


def confirm(kits,raw,err):
    for kit in kits:
        p=sp.run([kit/"check"],input=raw,capture_output=True,timeout=30)
        assert (p.returncode,p.stdout,p.stderr)==(2 if err else 0,b"",err)
        status,out,e=outputs(kit,raw)
        assert (status,e)==(p.returncode,err) and bool(out)!=bool(err)


def verify(a,b,work,name,items,seen,expected=None):
    counts=[0,0]
    digests=[sha256(),sha256()]
    changes=set()
    n=0
    while group:=list(islice(items,16)):
        paths=[]
        for j,(_,raw) in enumerate(group):
            path=work/str(j)
            path.write_bytes(raw)
            paths.append(path)
        versions=[batch([k/"check-series" for k in kits],work,paths,brief=True) for kits in (a,b)]
        for (key,raw),old,new in zip(group,*versions,strict=True):
            n+=1
            errors=[]
            for ver,row in enumerate((old,new)):
                obj=json.loads(row)
                status,err=obj["status"],obj["error"]
                msg=(json.dumps(err,separators=(",",":"))+"\n").encode() if err else b""
                assert status in (0,2) and row==encoded(status,msg)
                counts[ver]+=status==0
                digests[ver].update(sha256(raw).digest()+bytes([status])+sha256(msg).digest())
                errors.append(msg)
            h=sha256(raw).hexdigest()
            if old!=new:
                assert errors[0] and (b"remove" in raw or b"truncate" in raw),(name,key,raw[:100])
                confirm(a,raw,errors[0])
                confirm(b,raw,errors[1])
                try:
                    Compiler(raw.decode()).build(library=True)
                except Error as e:
                    assert errors[1],(name,key,e)
                    py=f"{e.code}@{e.pos}"
                else:
                    py="ok"
                changes.add(key)
                print("delta",name,key,h,py,*[x.decode().strip() or "ok" for x in errors],flush=True)
                if name=="project":
                    assert (key in ACCEPT and not errors[1]) or (key==LIMITED and json.loads(errors[1])["pos"]=="44:4")
            if not errors[0] and h not in seen:
                seen.add(h)
                for k in range(0,len(a),2):
                    ref=outputs(a[k],raw)
                    if name=="project":
                        assert ref[0]==0 and ref[1]
                    for kit in (a[k+1],b[k],b[k+1]):
                        assert outputs(kit,raw)==ref,(name,key,kit)
    ids=[d.hexdigest() for d in digests]
    if expected:
        fields=expected.split()
        assert fields[:3]==[str(name),str(n),str(counts[0])] and fields[-1]==ids[0]
    else:
        assert n==145 and counts==[43,47] and changes==ACCEPT|{LIMITED}
    print("summary",name,n,*counts,len(changes),len(seen),*ids,flush=True)
    return n,counts[0]


def run(old,new,archive):
    a,b=([root/tag for tag in TAGS] for root in (old,new))
    with TemporaryDirectory() as temp:
        work=Path(temp)
        seen=set()
        if not archive:
            verify(a,b,work,"project",project(),seen)
            return
        emit_check.program=node_study.measured_generator
        logs=(HERE/"diagnostic-results/counter-replay.txt").read_text().splitlines()
        total=passed=0
        for i in range(6):
            group=driver_check.inputs(10000,None if i==0 else i-1)
            n,ok=verify(a,b,work,i,enumerate(s.encode() for s in group),seen,logs[i])
            total+=n
            passed+=ok
        assert (total,passed)==(200575,5649)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("old",type=Path)
    p.add_argument("new",type=Path)
    p.add_argument("--archive",action="store_true")
    args=p.parse_args()
    if not __debug__:
        p.error("use Python without -O")
    run(args.old.resolve(),args.new.resolve(),args.archive)
