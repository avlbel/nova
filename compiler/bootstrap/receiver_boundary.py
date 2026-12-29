"""Show the unresolved difference between a pending receiver and a moved owner."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from array_front import Compiler, Error
from loan_mixed import series
from loan_search import check_one


def cases():
    for loops, arg in ((False, "x"), (True, "x"), (True, "y")):
        for local in ("", "x", "y"):
            args = ",".join(k + ":&mut Array<usize>" for k in "xy" if k != local)
            stmt = "x.remove(t(&mut y, y.remove(" + arg + ")))"
            text = ("fn t(a:&mut Array<usize>,v:usize)->usize{return v}\n"
                    + "fn f(" + args + "){\n"
                    + (f"var {local}=Array<usize>()\n" if local else "")
                    + ("loop {" + stmt + "}" if loops else stmt) + "\n}")
            code = "E_MOVE" if loops and local == arg == "x" else "E_BORROW"
            yield text.encode(), code, arg == "y"


def audit(old, new):
    with TemporaryDirectory() as work:
        paths = []
        rows = list(cases())
        for i, (raw, _, _) in enumerate(rows):
            path = Path(work) / f"{i}.nova"
            path.write_bytes(raw)
            paths.append(path)
        for (raw, expected, moved), a, b in zip(rows, series(old, paths), series(new, paths), strict=True):
            try:
                Compiler(raw.decode()).build(library=True)
            except Error as err:
                code, pos = err.code, err.pos
            else:
                raise AssertionError(raw)
            assert not check_one(old, raw, a) and not check_one(new, raw, b)
            x, y = json.loads(a), json.loads(b)
            print(code, pos, x["pos"], y["pos"])
            assert x["code"] == y["code"] == "B4_BORROW"
            assert x["reason"] == y["reason"] == "overlap"
            assert (a != b) == moved and code == expected
            assert x["pos"] != pos and (y["pos"] == pos) == moved


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    audit(args.old.resolve(), args.new.resolve())
