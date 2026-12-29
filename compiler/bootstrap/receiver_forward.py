"""An error in a later callee can precede the apparent access in the caller."""

import json
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory


def cases():
    common = ("fn t(a:&mut Array<usize>,v:usize)->usize{return v}\n"
              "fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>){\n"
              "x.remove(y.remove(t(&mut y,c(&mut x))))\n}\n")
    for result, code in (("false", "E_TYPE"), ("missing()", "E_UNKNOWN"), ("0", "E_BORROW")):
        direct = "fn c(a:&mut Array<usize>)->usize{return " + result + "}"
        yield "direct", (common + direct).encode(), code
        transitive = ("fn c(a:&mut Array<usize>)->usize{return d()}\n"
                      "fn d()->usize{return " + result + "}")
        yield "chain", (common + transitive).encode(), code


def audit(old, new, first):
    from array_front import Compiler, Error
    from loan_mixed import series
    from loan_search import check_one
    with TemporaryDirectory() as work:
        paths = []
        grid = list(cases())
        for i, (_, raw, _) in enumerate(grid):
            path = Path(work) / f"{i}.nova"
            path.write_bytes(raw)
            paths.append(path)
        for (name, raw, expected), a, b in zip(grid, series(old, paths), series(new, paths), strict=True):
            try:
                Compiler(raw.decode()).build(library=True)
            except Error as err:
                code, pos = err.code, err.pos
            else:
                raise AssertionError(raw)
            assert code == expected
            assert not check_one(old, raw, a) and not check_one(new, raw, b)
            x, y = json.loads(a), json.loads(b)
            print(name, code, pos, x["pos"], y["pos"], flush=True)
            assert x["code"] == y["code"] == "B4_BORROW"
            assert x["reason"] == y["reason"] == "overlap"
            assert x["pos"] == "3:30" and y["pos"] == ("3:21" if first else "3:30")
            assert x["span"] == [147, 148]
            assert y["span"] == ([138, 139] if first else [147, 148])
            assert (a == b) == (not first)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--rejected", action="store_true", help="reproduce the rejected variant")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    audit(args.old.resolve(), args.new.resolve(), args.rejected)
