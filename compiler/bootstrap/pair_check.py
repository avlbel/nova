"""Independent lexical scope labels, old refusals and mixed errors for two local owners."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import combinations_with_replacement
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dual_check import invocation
from dual_order import python_error
from loan_kits import manifest
from pair_values import targets
from series_replay import batch,encoded,TAGS

HERE = Path(__file__).resolve().parent
MINI = HERE/"pair-cases"
CONFLICT = {
    "type-two": ("E_TYPE","4:12","B4_CHECK","type_mismatch","4:3"),
    "order-two": ("E_TYPE","5:12","B4_BORROW","overlap","5:19"),
    "loan-two": ("E_BORROW","5:25","B4_BORROW","overlap","5:25"),
}


def positions():
    # r, y, n, z, l, w, u, v and m are lexical areas, not indices in B4.
    template = """fn f(flag:bool){
@r
if flag {
@y
if flag {
@z
} else {
@l
}
@y
} else {
@n
while flag {
@w
break
}
@n
}
@r
while flag {
@u
if flag {
@v
}
@u
break
}
@r
while flag {
@m
break
}
@r
}
"""
    labels = [line[1:] for line in template.splitlines() if line.startswith("@")]
    for a,b in combinations_with_replacement(range(len(labels)),2):
        lines = []
        i = 0
        for line in template.splitlines():
            if line.startswith("@"):
                if i==a:
                    lines.append("var first=Array<usize>()")
                if i==b:
                    lines.append("var second=Array<usize>()")
                i += 1
            else:
                lines.append(line)
        yield "pos-%d-%d"%(a,b),("\n".join(lines)+"\n").encode(),labels[a]==labels[b]


def samples():
    for path in sorted(MINI.glob("*.txt")):
        yield path.stem,path.read_bytes(),path.stem.startswith("ok-")
    for name,raw,*_ in targets():
        yield name,raw,True
    yield from positions()


def check(kit,raw):
    status,out,err = invocation(kit/"check",raw)
    assert status in (0,2) and out==b""
    code,body,issue = invocation(kit/"emit",raw)
    assert (status,err)==(code,issue) and bool(body)==(code==0)
    return encoded(status,err),body


def validate(name,raw,admit,rows):
    (old,body),(probe,pbody),(new,nbody) = rows
    diag = json.loads(old)["error"]
    if name=="ok-one":
        assert diag is None and old==probe==new and body==pbody==nbody
    else:
        assert (diag["code"],diag["reason"])==("B4_PROFILE","body"),(name,diag)
        if admit:
            assert probe==new==encoded(0,b"") and pbody==nbody,(name,new)
        else:
            assert old==new,(name,old,new)
    py = python_error(raw)
    if name in CONFLICT:
        issue = json.loads(probe)["error"]
        assert (*py,issue["code"],issue["reason"],issue["pos"])==CONFLICT[name]
    else:
        assert probe==new and pbody==nbody
        if not name.startswith("no-"):
            assert py==("ok",None),(name,py)
    return dict(name=name,python=py,source=sha256(raw).hexdigest(),
                before=diag,probe=json.loads(probe)["error"],after=json.loads(new)["error"],
                c=sha256(nbody).hexdigest() if nbody else None)


def run(root,work):
    cases = list(samples())
    assert len(cases)==136
    paths = []
    for i,(_,raw,_) in enumerate(cases):
        path = work/str(i)
        path.write_bytes(raw)
        paths.append(path)
    kits = [root/d/"owner-gcc" for d in ("A-plain","probe","B-plain")]
    replies = [[check(kit,raw) for _,raw,_ in cases] for kit in kits]
    records = [validate(*sample,rows) for sample,rows in zip(cases,zip(*replies),strict=True)]
    assert {row["name"] for row in records if row["probe"]!=row["after"]}==CONFLICT.keys()
    accepted = {row["name"] for row in records if row["c"] is not None}
    assert accepted=={k for k,_,ok in cases if ok}
    for ver,side in enumerate(("A","probe","B")):
        paths_by_kit = [kits[1]] if side=="probe" else [
            root/(side+post)/tag for post in ("","-plain") for tag in TAGS]
        for kit in paths_by_kit:
            manifest(kit)
        for order in (list(range(len(paths))),list(reversed(range(len(paths))))):
            for i in range(0,len(order),16):
                indices = order[i:i+16]
                rows = batch([k/"check-series" for k in paths_by_kit],
                             work,[paths[j] for j in indices],brief=True)
                assert rows==[replies[ver][j][0] for j in indices]
        # Check the two standalone commands separately on all hand-written inputs.
        bodies = {}
        for kit in paths_by_kit:
            key = kit.name.split("-")[0]
            for i,(name,raw,_) in enumerate(cases):
                if not name.startswith("pos-"):
                    row,body = check(kit,raw)
                    assert row==replies[ver][i][0]
                    assert bodies.setdefault((key,name),body)==body
    tally = Counter("ok" if row["c"] else "profile" for row in records)
    print(json.dumps(dict(counts=tally,files=len(records)),sort_keys=True))
    for row in records:
        print(json.dumps(row,sort_keys=True))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("kits",type=Path)
    if not __debug__:
        p.error("keep assertions")
    args = p.parse_args()
    with TemporaryDirectory() as work:
        run(args.kits.resolve(),Path(work))
