"""Show the unresolved difference between a pending receiver and a moved owner."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from array_front import Compiler, Error, position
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


def limits():
    from expr_check import nodes
    from verify import Parser

    header = ("fn c(a:&mut Array<usize>)->usize{return 0}\n"
              "fn t(a:&mut Array<usize>,v:usize)->usize{return v}\n"
              "fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>){\n")
    for method, depth, size in product(("push", "truncate", "remove"), (0, 1, 80), (255, 256, 257)):
        # Pad the last argument, after both conflicting uses. At depth 80
        # there are still at least four nodes left for binary additions.
        room = size - 11 - 3 * depth
        tail = "+z.len" if room % 2 else ""
        tail += "+0" * ((room - 3 * (room % 2)) // 2)
        arg = "z.truncate(" * depth + "y.remove(t(&mut y,c(&mut x)" + tail + "))" + ")" * depth
        p = Parser(arg)
        assert len(list(nodes(p.expr()))) == size and p.tok == "\n"
        text = header + f"x.{method}({arg})\n}}\n"

        def reply(needle):
            start = text.index(needle)
            msg = dict(code="B4_BORROW", reason="overlap", pos=position(text, start), span=[start, start+1])
            return (json.dumps(msg, separators=(",", ":")) + "\n").encode()

        old, correct = reply("&mut x"), reply("&mut y")
        try:
            Compiler(text).build(library=True)
        except Error as err:
            assert err.code == "E_BORROW" and err.pos == json.loads(correct)["pos"]
        else:
            raise AssertionError(text)
        yield text.encode(), old, correct if size <= 256 else old


def check_limits(old, new):
    with TemporaryDirectory() as work:
        rows = list(limits())
        assert len({raw for raw, _, _ in rows}) == len(rows) == 27
        for offset in range(0, len(rows), 16):
            batch = rows[offset:offset+16]
            paths = []
            for i, (raw, _, _) in enumerate(batch):
                path = Path(work) / f"{i}.nova"
                path.write_bytes(raw)
                paths.append(path)
            for kit, side in ((old, 1), (new, 2)):
                for row, got in zip(batch, series(kit, paths), strict=True):
                    assert got == row[side], (row, got)
                    assert not check_one(kit, row[0], got)
    print("sizes 255/256/257", len(rows), "relocated", sum(a != b for _, a, b in rows))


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
    check_limits(args.old.resolve(), args.new.resolve())
