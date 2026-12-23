"""Independent positions for conflicts in B4. This code never decides admission."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain
from pathlib import Path
import tempfile

import arithmetic_host
import driver_check as dc
from fixed_admission import Compiler, Error, edges, matrix

PREFIX = """fn inc(a:&mut Array<usize>)->usize{a[0]=a[0]+1
return a[0]}
fn take(a:&mut Array<usize>,v:usize)->usize{return v}
fn get(a:&Array<usize>,v:usize)->usize{return v}
fn pair(a:&Array<usize>,b:&Array<usize>,v:usize)->usize{return v}
fn test(x:&mut Array<usize>,y:&mut Array<usize>)->usize{
"""


def additional():
    for value in [
        "x[inc(&mut y)]",
        "get(&x,get(&x,0))",
        "take(&mut x,inc(&mut y))",
        "x[get(&x,0)]",
        "inc(&mut x)+x.len",
        "inc(&mut x)+inc(&mut x)",
    ]:
        yield "ok", PREFIX + "return " + value + "}"
    yield "ok", PREFIX + "x.push(inc(&mut y))\nreturn 0}"
    for value in [
        "x[inc(&mut x)]",
        "take(&mut x,x.len)",
        "take(&mut x,x[0])",
        "take(&mut x,get(&x,0))",
        "take(&mut x,inc(&mut x))",
        "get(&x,inc(&mut x))",
        "take(&mut x,get(&(x),0))",
        "take(&mut x,inc(&mut (x)))",
        "take(&mut y,inc(&mut y)+y.len)",
        "take(&mut x,0+x.len)",
        "pair(&x,&y,inc(&mut y)+inc(&mut x))",
        "pair(&x,&y,inc(&mut x)+inc(&mut y))",
        "pair(&x,&x,inc(&mut x)+inc(&mut x))",
    ]:
        yield "E_BORROW", PREFIX + "return " + value + "}"
    for value in ("x.push(inc(&mut x))", "x[inc(&mut x)]=0"):
        yield "E_BORROW", PREFIX + value + "\nreturn 0}"


def reference(label, src):
    try:
        Compiler(src).build(library=True)
    except Error as err:
        assert label == err.code, (label, src, err)
        return err.pos
    assert label in ("ok", "outside"), (label, src)


def check(exe, before):
    counts = Counter()
    digest = sha256()
    for label, src in chain(matrix(), edges(), additional()):
        pos = reference(label, src)
        raw = src.encode()
        result = dc.invoke(exe, raw, dc.FLAG)
        if before:
            old = dc.invoke(before, raw, dc.FLAG)
            assert result[:2] == old[:2] and (label == "E_BORROW" or result == old)
        if label == "ok":
            assert result[0] == 0 and result[1]
        else:
            assert result[0] == 2
            d = dc.decode(raw, result[2])
            dc.verify(src, d)
            if label == "E_BORROW":
                assert (d["code"], d["reason"], d["pos"]) == (
                    "B4_BORROW",
                    "overlap",
                    pos,
                ), (src, d, pos)
            else:
                assert d["code"] == "B4_PROFILE"
        counts[label] += 1
        for data in (raw, *result[1:]):
            digest.update(sha256(data).digest())
    print("sites", sum(counts.values()), dict(counts), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    opt.add_argument("--before", type=Path)
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "compiler"
        arithmetic_host.build(exe, args.cc, args.sanitize, places=True)
        check(exe, args.before)
