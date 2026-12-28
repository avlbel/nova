"""Nested B4 diagnostics across independent roots, branches and mixed errors."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from nested_borrow import Compiler, Error, PREFIX, invoke


# @ full Python position. ~ old B4 position if different.
# ^ earlier local conflict when Python reports a different class. The B4
# contract does not promise a common priority across different classes.
def cases():
    for row in (
        "return take(&mut x,take(&mut y,take(&mut z,@z.len)+y.len)+~x.len)",
        "return take(&mut x,take(&mut y,@x[0]+y.len)+x.len)",
        "return take(&mut x,take(&mut y,0)+take(&mut z,@z.len)+~x.len)",
        "return x[y[z[inc(@&mut z)]+inc(&mut y)]+inc(~&mut x)]",
        "x[y[z[inc(@&mut z)]+inc(&mut y)]+inc(~&mut x)]=0\nreturn 0",
        "x.push(y[z[inc(@&mut z)]+inc(&mut y)]+inc(~&mut x))\nreturn 0",
        "x.push(y[inc(@&mut y)]+z[inc(&mut z)]+inc(~&mut x))\nreturn 0",
        "x.push(take(&mut y,@y.len)+take(&mut z,z.len)+inc(~&mut x))\nreturn 0",
        "x.push(inc(@&mut x)+take(&mut y,y.len)+take(&mut z,z.len))\nreturn 0",
        "if false && take(&mut x,take(&mut y,@y.len)+~x.len)>0 {return 1}\nreturn 0",
        "if true {return take(&mut z,@z.len)} else {return take(&mut x,take(&mut y,y.len)+x.len)}",
        "if false {return take(&mut x,take(&mut y,@y.len)+~x.len)} else {return take(&mut z,z.len)}",
    ):
        yield "ordered", row, "E_BORROW", "overlap"
    for row in (
        "return take(&mut x,take(&mut y,@y.len)+~x.len+false)",
        "return take(&mut x,take(&mut y,@y.len)+true+~x.len)",
        "return x[take(&mut y,@y.len)+true+inc(~&mut x)]",
        "x.push(take(&mut y,@y.len)+true+inc(~&mut x))\nreturn 0",
        "if false {return take(&mut x,take(&mut y,@y.len)+~x.len)} else {return take(&mut z,true)}",
    ):
        yield "borrow then type", row, "E_BORROW", "overlap"
    for row in (
        "return take(&mut x,take(&mut y,@true)+~x.len)",
        "return take(&mut x,take(&mut y,@absent)+~x.len)",
        "return x[take(&mut y,@true)+inc(~&mut x)]",
        "x.push(take(&mut y,@true)+inc(~&mut x))\nreturn 0",
        "x.push(take(&mut y,@absent)+inc(~&mut x))\nreturn 0",
        "return take(&mut x,take(&mut y,@true)+take(&mut y,^y.len)+~x.len)",
        "return x[take(&mut y,@true)+take(&mut y,^y.len)+inc(~&mut x)]",
        "x.push(take(&mut y,@true)+take(&mut y,^y.len)+inc(~&mut x))\nreturn 0",
    ):
        yield "different priorities", row, "E_TYPE", "overlap"
    for row in (
        "return take(&mut x,@true)+take(&mut y,y.len)",
        "return take(&mut x,@true)+take(&mut y,take(&mut x,x.len)+y.len)",
        "if true {return take(&mut x,@true)} else {return take(&mut y,take(&mut x,x.len)+y.len)}",
    ):
        yield "type first", row, "E_TYPE", "type_mismatch"
    yield "name first", "return take(&mut x,@absent)+take(&mut y,y.len)", "E_TYPE", "unknown_variable"
    yield "profile", "return @unknown(take(&mut y,y.len))", "E_UNKNOWN", "body"
    yield "profile", "return take(@&x,take(&mut y,y.len))", "E_TYPE", "body"


def position(src, at):
    return f"{src.count(chr(10), 0, at) + 1}:{at - src.rfind(chr(10), 0, at)}"


def expected(row, category, reason):
    marked = PREFIX + row + "}"
    if reason == "body":
        marked = marked.replace("fn f(", "fn ~f(")
    locs = {}
    src = ""
    for ch in marked:
        if ch in "@~^":
            assert ch not in locs
            locs[ch] = len(src)
        else:
            src += ch
    try:
        Compiler(src).build(library=True)
    except Error as err:
        assert (err.code, err.pos) == (category, position(src, locs["@"])), (src, err.code, err.pos)
    else:
        raise AssertionError(src)

    def json_at(at):
        code = {"body": "B4_PROFILE", "overlap": "B4_BORROW"}.get(reason, "B4_CHECK")
        length = len(re.match(r"[a-z]+|&", src[at:])[0])
        start = len(src[:at].encode())
        answer = dict(code=code, reason=reason, pos=position(src, at), span=[start, start+length])
        return json.dumps(answer, separators=(",", ":")).encode() + b"\n"

    old = json_at(locs.get("~", locs["@"]))
    wanted = {old}
    if category == "E_BORROW":
        wanted = {json_at(locs["@"])}
    if "^" in locs:
        wanted.add(json_at(locs["^"]))
    return src.encode(), old, wanted


def audit(kit, root, baseline):
    counts, changed, failures = Counter(), Counter(), Counter()
    paths, replies = [], []
    for group, row, category, reason in cases():
        raw, old, wanted = expected(row, category, reason)
        out, result = invoke(kit, raw)
        assert not out and result
        counts[group] += 1
        if result != old:
            changed[group] += 1
        if result not in ({old} if baseline else wanted):
            print(row, result, old if baseline else wanted)
            failures[group] += 1
        path = root / f"{len(paths)}.nova"
        path.write_bytes(raw)
        paths.append(path)
        replies.append(result)
    if (kit / "check-series").is_file():
        for begin in range(0, len(paths), 16):
            p = sp.run([kit / "check-series", *paths[begin:begin+16]], capture_output=True, timeout=15)
            assert (p.returncode, p.stdout, p.stderr) == (0, b"".join(replies[begin:begin+16]), b"")
    print("mixed", sum(counts.values()), dict(counts), "changed", dict(changed))
    assert not failures, dict(failures)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("kit", type=Path)
    args.add_argument("--baseline", action="store_true")
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(options.kit, Path(work), options.baseline)
