"""Reissue all 128 combinations. Check the original and the private-shrink manifests."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from check_install import options, target
from column_install import compare
from native_time import stamp
from series_install import HERE, TAGS, TOOLS

SWITCH="--array-shrink"
NAMES=("emit","check","prefix.h","c11.sh","check-series")
NEW=b"fn compact(a:&mut Array<usize>){a.remove(0)\na.truncate(a.len)}"
GOOD=b"fn f(a:&mut Array<usize>){a.push(0)}"
BAD=b"fn f(a:&mut Array<i32>){a.remove(0)}"
CONFLICT=b"fn g(a:&mut Array<usize>)->usize{return a.len}\nfn f(a:&mut Array<usize>){a.truncate(g(&mut a))}"


def expected(kits,tag,steps,series,pack,split,shrink):
    manifest,access=target(kits,tag,steps,series,split)
    prior=json.loads((HERE/"check-install-results/matrix.json").read_text())
    row,=[r for r in prior if r["tag"]==tag and r["options"]==options(steps,series,pack,split)]
    assert stamp(manifest)[1]==row["manifest"]
    if not shrink:
        return manifest,access
    archived=json.loads((HERE/"array-change/matrix.json").read_text())
    ref=archived[tag][f"e{int(steps)}c{int(split)}p{int(pack)}"]
    full=b"".join((ref[n][1]+"  "+n+"\n").encode() for n in NAMES)
    assert stamp(full)==ref["SHA256SUMS"]
    return (full if series else b"".join(full.splitlines(keepends=True)[:-1])),access


def probe(kit,series,shrink,root):
    lines=[]
    paths=[]
    for i,raw in enumerate((NEW,BAD,GOOD,CONFLICT,NEW,GOOD)):
        ok=raw==GOOD or (raw==NEW and shrink)
        code=b"B4_BORROW" if shrink and raw==CONFLICT else b"B4_PROFILE"
        p=sp.run([kit/"check"],input=raw,capture_output=True,timeout=10)
        assert not p.stdout and p.returncode==(0 if ok else 2) and bool(p.stderr)!=ok,p
        assert ok or json.loads(p.stderr)["code"].encode()==code
        q=sp.run([kit/"emit","--diagnostics=json"],input=raw,capture_output=True,timeout=10)
        assert (q.returncode,q.stderr)==(p.returncode,p.stderr) and bool(q.stdout)==ok
        if ok and raw==NEW:
            assert q.stdout.count(b"memmove(")==1 and q.stdout.count(b"resize_frame(")==2
        path=root/f"{i}.nova"
        path.write_bytes(raw)
        paths.append(path)
        lines.append(p.stderr or b"0\n")
    if series:
        p=sp.run([kit/"check-series",*paths],capture_output=True,timeout=10)
        assert (p.returncode,p.stdout,p.stderr)==(0,b"".join(lines),b"")


def install(index, task, kits, env, *, lookup=expected, extra=None):
    tag,steps,series,pack,split,shrink=task
    profile,cc=tag.split("-")
    reference=lookup(kits,*task)
    opts=options(steps,series,pack,split)
    if shrink:
        opts.insert((index//2)%(len(opts)+1),SWITCH)
    with TemporaryDirectory() as work:
        root=Path(work)
        kit=root/"moved kit"
        dest=root/"temporary"
        p=sp.run(["bash","build_b4.sh","--profile",profile,*opts,"--cc",cc,
                  "--seed",kits/tag/"emit",dest],cwd=HERE,env=env,capture_output=True,timeout=420)
        assert (p.returncode,p.stdout,p.stderr)==(0,b"",b""),(task,p)
        assert not list(root.glob(".nova-b4.*"))
        emit,manifest=compare(dest,kit,reference)
        probe(kit,series,shrink,root)
        if extra is not None:
            extra(kit,series,shrink,root)
        # One separate checker for each command choice and profile/tool pair.
        if not steps and series and not pack:
            single=[SWITCH] if shrink else []
            if split:
                single.append("--split-check")
            out=root/"fresh checker"
            cmd=["bash","build_series_check.sh",*single,"--local","--brief","--cc",cc,kit,out]
            sp.run(cmd,env=env,cwd=HERE,check=True,timeout=120)
            assert out.read_bytes()==(kit/"check-series").read_bytes()
    print(index,tag,*opts,file=sys.stderr,flush=True)
    return dict(tag=tag,options=opts,emit=emit,manifest=manifest)


def audit(kits,jobs, *, lookup=expected, extra=None):
    tasks=list(product(TAGS,*([(False,True)]*5)))
    assert len(tasks)==128
    with TemporaryDirectory() as temp:
        tools=Path(temp)
        for t in [*TOOLS.split(),"ln"]:
            (tools/t).symlink_to(shutil.which(t))
        env=dict(PATH=str(tools),LC_ALL="C")
        assert not any(shutil.which(x,path=env["PATH"]) for x in ("git","python3","python"))
        def run(item):
            return install(*item,kits,env,lookup=lookup,extra=extra)
        with ThreadPoolExecutor(jobs) as pool:
            rows=list(pool.map(run,enumerate(tasks)))
    assert len({r["manifest"] for r in rows})==64
    print(json.dumps(rows,indent=1))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("kits",type=Path)
    p.add_argument("--jobs",type=int,choices=(1,2,3,4),default=1)
    args=p.parse_args()
    if not __debug__:
        p.error("use Python without -O")
    audit(args.kits.resolve(),args.jobs)
