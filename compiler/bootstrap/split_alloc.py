"""Measure explicit allocation requests in three B4 drivers on identical invocations."""
from argparse import ArgumentParser
import csv
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from unify_alloc import build, point, FLAG, invoke, validate, CC, PROFILES, inputs


def compare(size, cap, expected, baseline, common, split):
    t, orig, a = baseline
    u, shared, b = common
    v, phased, c = split
    assert t == u == v
    if not t:
        assert baseline == common == split == (0,0,[])
        return
    assert 2 <= t <= size+2 and len(a) in (16,19) and len(b)==19
    assert a[:12] == b[:12] == c[:12]
    assert a[12:14] == c[12:14]
    front, result, scratch, graph = sum(a[:12]),sum(a[12:14]),sum(a[14:16]),sum(a[16:])
    assert front == 40*(size+2)+288*t
    assert a[8]+a[11]==64*t and a[1]+a[2]==16*t
    assert a[14:16] == [8*max(1,size),8*max(1,cap)]
    assert orig==sum(a) and shared==sum(b)==front+160*t+scratch
    assert graph == 0 or graph >= 8*t+56
    # Allocation of the graph is observable in the reference implementation.
    # An admitted module still needs the two output arrays at zero capacity.
    bound = len(a)==19
    diagnostic = expected[2]
    admitted = expected[0]==0 or b'"generation"' in diagnostic
    assert not admitted or bound
    assert c == a[:14]+a[16:]+(a[14:16] if admitted else [])
    assert len(c)==14+3*bound+2*admitted
    assert sum(c)==front+result+graph+scratch*admitted
    assert phased==max(front,front-64*t+result+graph,front-80*t+result+scratch*admitted)
    assert phased<=orig and sum(c)<=sum(a)


def cases(docs):
    for name,(raw,code) in docs.items():
        yield name,raw,code
    for size in (1024,131072):
        for count in (1,size//8,size//2,size):
            yield f"bad_{size}_{count}",(b"?"*count).ljust(size),"E_SYNTAX"
    yield "only_lines",b"\n"*131072,"B4_EMIT"
    yield "many_lines",docs["small"][0].ljust(131072,b"\n"),"ok"
    yield "hidden_cycle",b"fn f()->bool{return false && f()}","B4_CYCLE"


def run(root,args):
    sp.run(["sha256sum","-c","--strict","--quiet","SHA256SUMS"],cwd=args.kit,check=True)
    docs = inputs("split")
    variants = [build(root/"original",args,docs,False), build(root/"common",args,docs,True),
                build(root/"split",args,docs,True,split=True)]
    writer = csv.writer(sys.stdout,lineterminator="\n")
    writer.writerow("profile cc input bytes limit tokens calls_a sum_a peak_a calls_b sum_b peak_b calls_c sum_c peak_c".split())
    for name,raw,code in cases(docs):
        default = invoke(args.kit/"emit",raw,FLAG)
        validate(raw,code,"emit",default)
        limits = [None,0,1]
        if code=="ok":
            total = len(default[1])
            assert total>1
            limits += [total-1,total]
        for cap in limits:
            opt = [] if cap is None else [str(cap)]
            expected = invoke(args.kit/"emit",raw,FLAG,*opt)
            if code!="ok" or cap is None or cap==len(default[1]):
                assert expected == default, name
            else:
                assert expected[0]==2 and b'"generation"' in expected[2], (name,cap,expected[2])
            rows = [point(app,raw,expected,*opt,detail=True) for app in variants]
            compare(len(raw),32*len(raw)+256 if cap is None else cap,expected,*rows)
            writer.writerow([args.profile,args.cc,name,len(raw),"default" if cap is None else cap,
                             rows[0][0],*(v for _,peak,vals in rows for v in (len(vals),sum(vals),peak))])


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kit",type=Path)
    parser.add_argument("--cc",choices=CC,default="gcc")
    parser.add_argument("--profile",choices=PROFILES,default="owner")
    args = parser.parse_args()
    args.kit = args.kit.resolve(strict=True)
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        run(Path(work),args)
