"""Exploratory assignment and nested-error grid for A/B with --array-shrink --with-series."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from array_front import Compiler, Error, position


PREFIX = ("// Ёж\r\n"
          "fn t(a:&mut Array<usize>,v:usize)->usize{return v}\r\n"
          "fn c(a:&mut Array<usize>)->usize{return 0}\r\n"
          "fn f(x:&mut Array<usize>,y:&mut Array<usize>){\r\n\t")
TERMS = ("0", "(y).len", "(x).len", "t(&mut y,((y)).len)", "t(&mut y,c(&mut y))",
         "t(&mut x,x[0])", "t(&mut x,((x)).len)", "c(&mut x)", "c(&mut y)",
         "false", "missing()", "x", "y")


def cases():
    for left, right in product(TERMS, repeat=2):
        yield "assign", f"x[{left}]={right}"
    for method, base, tail, arg in product(("remove", "truncate", "push"),
                                            ("y", "(y)", "((y))"), ("", "+c(&mut x)"), TERMS):
        for group, term in (("index", f"{base}[{arg}]"), ("method", f"{base}.{method}({arg})")):
            yield group, f"x.{method}(t(&mut y,{term}{tail}))"


def series(kit, paths):
    p = sp.run([kit / "check-series", *paths], capture_output=True, timeout=150)
    assert (p.returncode, p.stderr) == (0, b""), (kit, p)
    lines = p.stdout.splitlines(keepends=True)
    assert len(lines) == len(paths) and all(line.endswith(b"\n") for line in lines)
    return lines


def emit(kit, raw):
    p = sp.run([kit / "emit", "--diagnostics=json"], input=raw, capture_output=True, timeout=75)
    assert (p.returncode, p.stderr) == (0, b"") and p.stdout, (kit, raw, p)
    return p.stdout


def diagnostic(raw, line):
    d = json.loads(line)
    assert set(d) == {"code", "reason", "pos", "span"}
    start, end = d["span"]
    assert type(start) is type(end) is int and 0 <= start < end <= len(raw)
    assert d["pos"] == position(raw.decode(), len(raw[:start].decode()))
    if d["code"] == "B4_BORROW":
        assert d["reason"] == "overlap" and start >= len(PREFIX.encode())
        assert raw[start:end] in (b"x", b"y", b"(", b"&")
    else:
        assert (d["code"], d["reason"], raw[start:end]) in (
            ("B4_PROFILE", "body", b"f"), ("B4_CHECK", "type_mismatch", b"false"))
    return d


def compare(group, raw, a, b, counts):
    x, y = diagnostic(raw, a), diagnostic(raw, b)
    assert x["code"] == y["code"], (raw, a, b)
    counts[x["code"]] += 1
    if x["code"] != "B4_BORROW":
        assert a == b
        return
    if group == "assign":
        # B4 checks the left place first. No relocation across the assignment.
        cut = raw.index(b"=", len(PREFIX.encode()))
        assert (x["span"][0] < cut) == (y["span"][0] < cut), (raw, a, b)
    try:
        Compiler(raw.decode()).build(library=True)
    except Error as err:
        assert err.code in ("E_BORROW", "E_TYPE", "E_UNKNOWN")
        counts[err.code] += 1
        counts["moved_" + err.code] += int(a != b)
        if err.code == "E_BORROW":
            old, new = x["pos"] == err.pos, y["pos"] == err.pos
            assert not old or new, (raw, err.pos, x, y)
            counts["matched_A"] += old
            counts["matched_B"] += new
    else:
        raise AssertionError(("false rejection", raw))


def audit(old, new, root):
    rows = [(group, (PREFIX + body + "\r\n}").encode()) for group, body in cases()]
    assert len(rows) == len({raw for _, raw in rows}) == 637
    counts = {name: Counter() for name in ("assign", "index", "method")}
    digests = (sha256(), sha256())
    for i in range(0, len(rows), 16):
        batch = rows[i:i + 16]
        paths = [root / f"{j}.nova" for j in range(len(batch))]
        for path, (_, raw) in zip(paths, batch, strict=True):
            path.write_bytes(raw)
        for (group, raw), a, b in zip(batch, series(old, paths), series(new, paths), strict=True):
            stat = counts[group]
            stat["cases"] += 1
            body = b""
            if a == b"0\n":
                assert b == a
                Compiler(raw.decode()).build(library=True)
                body = emit(old, raw)
                assert body == emit(new, raw), raw
                stat["ok"] += 1
            else:
                compare(group, raw, a, b, stat)
            for h, row in zip(digests, (a, b), strict=True):
                for part in (raw, row, body):
                    h.update(sha256(part).digest())
    total = sum(counts.values(), Counter())
    for name, result in (*counts.items(), ("total", total)):
        print(name, dict(sorted(result.items())))
    for side, h in zip("AB", digests, strict=True):
        print(side, "source, check-series, admitted C", h.hexdigest())
    assert (total["ok"], total["B4_BORROW"], total["B4_PROFILE"], total["B4_CHECK"]) == (20, 549, 51, 17)
    assert (total["E_BORROW"], total["matched_A"], total["matched_B"]) == (457, 52, 257)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        audit(args.old.resolve(strict=True), args.new.resolve(strict=True), Path(work))
