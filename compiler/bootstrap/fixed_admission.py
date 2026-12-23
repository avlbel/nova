"""Label an independent set of B5 admissions before the first generation."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path

from subset import Compiler, Error


def borrow(write):
    return "&mut " if write else "&"


def matrix():
    # The first argument is held across both later arguments. The second
    # argument is a scalar, so its nested loan ends before the third begins.
    for a, wa, b, wb, c, wc in product("xy", (False, True), repeat=3):
        prefix = f"""struct Cell{{n:usize}}
fn get(a:&Array<Cell>)->usize{{return a[0].n}}
fn next(a:&mut Array<Cell>)->usize{{
    a[0].n=a[0].n+1
    return a[0].n
}}
fn join(a:{borrow(wa)}Array<Cell>,n:usize,b:{borrow(wc)}Array<Cell>)->usize{{
    return a[0].n+n+b[0].n
}}
fn test(x:&mut Array<Cell>,y:&mut Array<Cell>)->usize{{
"""
        nested = "next" if wb else "get"
        call = f"join({borrow(wa)}{a},{nested}({borrow(wb)}{b}),{borrow(wc)}{c})"
        conflict = (a == b and (wa or wb)) or (a == c and (wa or wc))
        for dest in ("", "x", "y"):
            if not dest:
                body = f"return {call}"
            else:
                # The destination is evaluated after the entire right side.
                body = f"{dest}[0].n={call}\nreturn {dest}[0].n"
            yield "E_BORROW" if conflict else "ok", prefix + body + "\n}\n"


def edges():
    yield "outside", "fn keep(x:&i32)->&i32{return x}"
    yield "outside", "fn use(){let a=Array<i32>()\nlet b=a}"
    yield "outside", "fn move(a:&mut Array<i32>){let b=a}"
    yield "E_ESCAPE", "fn bad()->&i32{let x=1\nreturn &x}"
    yield "E_ESCAPE", "fn bad()->&i32{var a=Array<i32>()\na.push(1)\nreturn &a[0]}"
    yield "E_MOVE", "fn bad(){let a=Array<i32>()\nlet b=a\nlet c=a}"


def prepare(folder):
    if not __debug__:
        raise SystemExit("use Python without -O")
    cases = [*matrix(), *edges()]
    assert len(set(src for _, src in cases)) == len(cases) == 198
    folder.mkdir()
    counts = Counter()
    digest = sha256()
    with (folder / "cases").open("x") as out:
        for i, (label, src) in enumerate(cases):
            try:
                Compiler(src).build(library=True)
            except Error as err:
                assert err.code == label, (label, src, err)
            else:
                assert label in ("ok", "outside"), (label, src)
            (folder / f"{i}.nova").write_text(src)
            print(i, label, file=out)
            digest.update(f"{label}\0{src}\0".encode())
            counts[label] += 1
    print("admission", len(cases), dict(counts), digest.hexdigest())


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    prepare(opt.parse_args().folder)
