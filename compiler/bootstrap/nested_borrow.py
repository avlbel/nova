"""Ordered conflicts with independent roots in a B4 kit, without building it."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from subset import Compiler, Error


PREFIX = """// Порядок займов
fn take(a:&mut Array<usize>,v:usize)->usize{return v}
fn get(a:&Array<usize>,v:usize)->usize{return v}
fn inc(a:&mut Array<usize>)->usize{return a.len}
fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>)->usize{
"""

# Frames hold access to one root for the whole argument. Reads of the
# receiver of push and of an indexed destination allow another read.
FRAMES = {
    "take": "take(&mut {r},{v})",
    "get": "get(&{r},{v})",
    "index": "{r}[{v}]",
    "store": "{r}[{v}]=0\nreturn 0",
    "push": "{r}.push({v})\nreturn 0",
}
ACTIONS = ("inc(@&mut z)", "@{}.len", "@{}[0]", "get(@&{},0)", "inc(@&mut {})")


def access(frame, root, pattern):
    text = pattern.format(root)
    same = "{}" in pattern
    conflict = same and (frame == "take" or "&mut" in pattern)
    return text if conflict else text.replace("@", "")


def matrix():
    for outer, inner, first, second, reverse in product(
            FRAMES, ("take", "get", "index"), ACTIONS, ACTIONS, (False, True)):
        direct = access(outer, "x", first)
        nested = FRAMES[inner].format(r="y", v=access(inner, "y", second))
        # At this last use y is free, even if the inner frame was exclusive.
        ordered = (direct, nested) if reverse else (nested, direct)
        expression = "+".join((*ordered, "inc(&mut y)"))
        statement = FRAMES[outer].format(r="x", v=expression)
        if outer not in ("store", "push"):
            statement = "return " + statement
        group = ("outer" if reverse else "inner") + str(statement.count("@"))
        yield group, PREFIX + statement + "}"


def extras():
    # The ampersand of an inner call may itself conflict before its argument.
    for value in (
        "take(&mut x,take(@&mut x,@x.len)+@x.len)",
        "take(&mut x,get(@&x,@x.len)+@x.len)",
        "take(&mut x,take(&mut y,take(&mut z,@z.len)+@y.len)+@x.len)",
        "take(&mut x,take(&mut y,@x.len+@y.len)+@x.len)",
        "take(&mut x,@x.len+take(&mut y,@y.len)+@x.len)",
        "take(&mut x,take(&mut y,take(&mut z,0)+inc(&mut z))+inc(&mut y))",
    ):
        yield "nested", PREFIX + "return " + value + "}"

    # Field on an index whose rank records an outer conflict. A record
    # element tag on an id may exceed 8 without indicating any overlap.
    prefix = """struct Marker{dummy:usize}
struct Item{value:usize}
fn put(a:&mut Array<Item>)->usize{return a.len}
""" + PREFIX.replace("x:&mut Array<usize>", "x:&mut Array<Item>")
    for index in ("take(&mut y,@y.len)+put(@&mut x)", "put(@&mut x)+take(&mut y,@y.len)",
                  "take(&mut y,@y.len)+0", "take(&mut y,0)+0"):
        for context in ("return x[{}].value", "x[{}].value=0\nreturn 0"):
            yield "field", prefix + context.format(index) + "}"


def expected(marked):
    # All marked tokens are one ASCII character. The earlier access
    # is the first conflict in these strict, left-to-right expressions.
    raw = marked.replace("@", "")
    at = marked.find("@")
    pos = f"{marked.count(chr(10), 0, at) + 1}:{at - marked.rfind(chr(10), 0, at)}"
    try:
        Compiler(raw).build(library=True)
    except Error as err:
        assert at >= 0 and (err.code, err.pos) == ("E_BORROW", pos), (raw, err.code, err.pos)
    else:
        assert at < 0, raw
        return raw.encode(), b""
    start = len(marked[:at].encode())
    row = dict(code="B4_BORROW", reason="overlap", pos=pos, span=[start, start + 1])
    return raw.encode(), json.dumps(row, separators=(",", ":")).encode() + b"\n"


def invoke(kit, raw):
    def run(*cmd):
        return sp.run(cmd, input=raw, capture_output=True, timeout=10)
    check = run(kit / "check")
    out = run(kit / "emit", "--diagnostics=json")
    assert not check.stdout and (check.returncode, check.stderr) == (out.returncode, out.stderr)
    assert out.returncode in (0, 2) and bool(out.stderr) == bool(out.returncode)
    assert bool(out.stdout) != bool(out.returncode)
    return out.stdout, out.stderr


def audit(kit, root, previous):
    rows = [*matrix(), *extras()]
    replies = []
    counts, mismatches = Counter(), Counter()
    changed = 0
    seen = set()
    digest = sha256()
    for i, (group, marked) in enumerate(rows):
        raw, error = expected(marked)
        assert raw not in seen
        seen.add(raw)
        out, result = invoke(kit, raw)
        assert bool(result) == bool(error), (raw, error, result)
        if result != error:
            if not mismatches:
                print("first mismatch", raw, error, result)
            mismatches[group] += 1
        counts[group, bool(error)] += 1
        if previous:
            before, old = invoke(previous, raw)
            assert before == out and bool(old) == bool(result)
            if old != error:
                assert json.loads(old)["code"] == "B4_BORROW"
                changed += 1
        (root / f"{i}.nova").write_bytes(raw)
        replies.append(result or b"0\n")
        for value in (raw, error, out):
            digest.update(sha256(value).digest())
    if (kit / "check-series").is_file():
        for begin in range(0, len(rows), 16):
            expected_lines = replies[begin:begin + 16]
            paths = [root / f"{i}.nova" for i in range(begin, begin + len(expected_lines))]
            p = sp.run([kit / "check-series", *paths], capture_output=True, timeout=15)
            assert (p.returncode, p.stdout, p.stderr) == (0, b"".join(expected_lines), b"")
    print("ordered", len(rows), dict(counts))
    if previous:
        print("previous mismatches", changed)
    print("source, expectation, C", digest.hexdigest())
    assert not mismatches, dict(mismatches)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("kit", type=Path)
    args.add_argument("--before", type=Path)
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(options.kit, Path(work), options.before)
