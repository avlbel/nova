"""Ordered access model. A and B have identical features except for position selection."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from array_front import SITES, series, single
from subset import Compiler, Error


X, Y, Z, ITEMS = "buffer", "other", "spare", "cells"
PREFIX = """// Перед проверкой ёж
struct Marker{mark:usize}
struct Cell{value:usize}
fn put(a:&mut Array<usize>,v:usize)->usize{return v}
fn get(a:&Array<usize>,v:usize)->usize{return v}
fn use_cells(a:&mut Array<Cell>,v:usize)->usize{return v}
fn see_cells(a:&Array<Cell>,v:usize)->usize{return v}
"""
PAIR = "fn pair(a:&{}Array<usize>,b:&{}Array<usize>,v:usize)->usize{{return v}}\n"
HEAD = """fn probe(buffer:&mut Array<usize>,other:&mut Array<usize>,spare:&mut Array<usize>,cells:&mut Array<Cell>)->usize{
\t"""
END = "\nreturn 0"


@dataclass(frozen=True)
class Piece:
    text: str
    # In check order, with two candidate offsets local to this piece.
    # B uses the action, A uses the first mention of its binding.
    events: tuple = ()


def join(*parts):
    text, events = "", []
    for part in parts:
        if isinstance(part, str):
            text += part
        else:
            events.extend((root, op, len(text) + b, len(text) + a) for root, op, b, a in part.events)
            text += part.text
    return Piece(text, tuple(events))


def ref(root, write):
    return Piece(("&mut " if write else "&") + "(" + root + ")",
                 ((root, "write" if write else "share", 0, 0),))


def release(root):
    return Piece("", ((root, "end", 0, 0),))


def call(root, write, arg="0"):
    ops = ("see_cells", "use_cells") if root == ITEMS else ("get", "put")
    return join(ops[write], "(", ref(root, write), ",", arg, ")", release(root))


def length(root, parens=0):
    return Piece("(" * parens + root + ")" * parens + ".len", ((root, "read", 0, parens),))


def index(root, arg, parens=0, field=0):
    # The base is temporarily shared, then read after checking the index.
    # The field belongs to the entire place, even ((cells)[0]).value.
    base = "(" * (field + parens) + root + ")" * parens
    suffix = ")" * field + ".value" if root == ITEMS else ""
    expr = join(base, "[", arg, "]", suffix)
    return Piece(expr.text, ((root, "hold", 0, 0), *expr.events,
                             (root, "end", 0, 0), (root, "read", 0, parens + field)))


def method(root, name, arg):
    expr = join(root, ".", name, "(", arg, ")")
    return Piece(expr.text, ((root, "hold", 0, 0), *expr.events, (root, "end", 0, 0)))


def conflicts(expr):
    pending, result = [], []
    for root, op, b, a in expr.events:
        if op == "end":
            previous = pending.pop()
            assert previous[0] == root
            continue
        write = op == "write"
        if op != "hold" and any(name == root and (write or unique) for name, unique in pending):
            result.append((b, a))
        if op != "read":
            pending.append((root, write))
    assert not pending
    return result


def program(stmt, header="", size=0, local=False):
    head = HEAD
    if local:
        head = head.replace("buffer:&mut Array<usize>,", "") + "var buffer=Array<usize>()\n\t"
    expr = join(PREFIX, header, head, stmt, "\n}\n")
    src = expr.text.replace("\n", "\r\n")
    padding = ""
    if size:
        padding = "//" + " " * (size - len(src.encode()) - 4) + "\r\n"
        assert len((padding + src).encode()) == size

    def offset(at):
        return len(padding) + at + expr.text.count("\n", 0, at)

    events = tuple((name, op, offset(b), offset(a)) for name, op, b, a in expr.events)
    return Piece(padding + src, events)


def sized_call(nodes, base):
    # put(&mut (buffer),(base).len) occupies six nodes, [0] seven.
    arg = index(base, "0", 1) if nodes % 2 else length(base, 1)
    return join("0+" * ((nodes - 6) // 2), call(X, True, arg))


def cases(shrink=True):
    # Two outstanding explicit arguments. Include identical roots and
    # a free third root. The final exclusive borrow follows the return.
    for left, right, second, base, n in product((False, True), (False, True),
                                               (X, Y), (X, Y, Z), (0, 2)):
        header = PAIR.format("mut " * left, "mut " * right)
        for arg in (length(X), length(Y, 1), call(X, False), call(Y, True),
                    index(X, length(Z), 1), call(Z, True, length(X, 1))):
            expr = join("pair(", ref(X, left), ",", ref(second, right), ",",
                        index(base, arg, n), ")", release(second), release(X))
            yield "pair", program(join("return ", expr, "+", call(X, True)), header)

    for name in (("push", "truncate", "remove") if shrink else ("push",)):
        for unique, reverse, leaf in product((False, True), (False, True),
                (length(X), length(Y, 2), call(Y, True), call(X, True),
                 call(Z, True, length(Y)), call(Z, False, call(X, True)))):
            nested = call(Y, unique, index(Y, index(Z, leaf), 1))
            direct = call(X, True)
            first, last = (direct, nested) if reverse else (nested, direct)
            arg = join(first, "+", last, "+", call(Y, True))
            yield name, program(join(method(X, name, arg), END))

        # A local owner and an exclusive parameter allow the same reads.
        # The receiver overlap is detected even before the 256-node gate.
        for local, arg in product((False, True), (
                length(X, 1), index(X, length(X, 1)), call(X, False, call(X, False)),
                join(call(Y, True, length(X)), "+", call(Y, True)),
                index(X, call(X, True)), call(Y, True, index(Y, length(Y, 2))),
                call(Y, True, index(Y, call(X, True))),
                *(sized_call(k, Z) for k in (255, 256, 257)))):
            yield name, program(join(method(X, name, arg), END), local=local)

    for unique, parens, field, leaf in product((False, True), (0, 1), (0, 2),
            (length(ITEMS), call(ITEMS, True), call(X, True, length(X, 1)), "0")):
        arg = call(ITEMS, unique, index(ITEMS, leaf, parens, field))
        for stmt in (join("return ", arg),
                     join(index(Z, arg), "=0", END),
                     join("let box=Cell{value:", arg, "}\nreturn box.value"),
                     join('if "ёж"=="ёж" || ', arg, " > 0 {return 1}", END),
                     join("if false {", index(ITEMS, "0"), "=", arg, "}", END)):
            yield "field", program(stmt)

    # Mixed errors. An earlier overlapping bare name precedes a type error.
    # For two expressions only, B4 still visits the LHS first.
    for op, n in product(("!", "-"), (0, 2)):
        value = Piece(op + "(" * n + Y + ")" * n, ((Y, "read", 1 + n, 0),))
        yield "unary", program(join("return ", call(Y, True, value)))
    lhs = index(X, call(X, True))
    rhs = call(Y, True, length(Y))
    yield "both-sides", program(join(lhs, "=", rhs, END))

    for conflict in (False, True):
        base = X if conflict else Y
        for nodes in (255, 256, 257):
            yield "nodes-" + str(nodes), program(join("return ", sized_call(nodes, base)))
        for size in (131071, 131072, 131073):
            expr = call(X, True, index(base, length(X, 1) if conflict else "0"))
            yield "bytes", program(join("return ", expr), size=size)


def position(src, at):
    return f"{1 + src.count(chr(10), 0, at)}:{at - src.rfind(chr(10), 0, at)}"


def message(src, at, code="B4_BORROW", reason="overlap"):
    if at is None:
        return b""
    token = re.match(r"[a-zA-Z_]+|[(&!-]", src[at:])[0]
    start = len(src[:at].encode())
    data = dict(code=code, reason=reason, pos=position(src, at), span=[start, start + len(token)])
    return json.dumps(data, separators=(",", ":")).encode() + b"\n"


def reference(group, expr):
    src = expr.text
    events = conflicts(expr)
    b = events[0][0] if events else None
    a = min((old for _, old in events), default=None)
    py = events[1][0] if group == "both-sides" else b
    sites = []
    try:
        code = Compiler(src).build(library=True)
    except Error as err:
        assert py is not None and (err.code, err.pos) == ("E_BORROW", position(src, py)), (
            group, src[-320:], events, err.code, err.pos)
    else:
        assert py is None, (group, src[-320:], events)
        sites = SITES.findall(code.encode())

    if group == "nodes-257":
        old = new = message(src, src.index("fn probe") + 3, "B4_PROFILE", "body")
    elif len(src.encode()) > 131072:
        old = new = b'{"code":"B4_INPUT","reason":"size","pos":null,"span":null}\n'
    else:
        old, new = message(src, a), message(src, b)
    return src.encode(), old, new, sites, len(events)


def audit(kits, root, shrink):
    counts, digests = {}, [sha256() for _ in range(4)]
    prefixes = [(kit / "prefix.h").read_bytes() for kit in kits]
    lines = [[] for _ in kits]
    paths, seen = [], set()
    for group, expr in cases(shrink):
        raw, old, new, sites, total = reference(group, expr)
        assert raw not in seen, (group, raw[-320:])
        seen.add(raw)
        path = root / f"{len(paths)}.nova"
        path.write_bytes(raw)
        paths.append(path)
        bodies = []
        for i, kit in enumerate(kits):
            error = (old, new)[i]
            lines[i].append(error or b"0\n")
            bodies.append(single(kit, prefixes[i], raw, error, sites))
        assert len(set(bodies)) == 1, (group, raw[-320:])
        row = counts.setdefault(group, Counter())
        row.update(cases=1, ok=int(not old), multiple=int(total > 1),
                   borrow=int(b"B4_BORROW" in old), changed=int(old != new))
        for digest, data in zip(digests, (raw, old, new, bodies[0]), strict=True):
            digest.update(sha256(data).digest())
    for i, kit in enumerate(kits):
        series(kit, paths, lines[i])
    for group, row in counts.items():
        print(group, dict(row))
    print("total", dict(sum(counts.values(), Counter())), "kits", len(kits))
    for label, digest in zip(("sources", "expected A", "expected B", "body"), digests, strict=True):
        print(label, digest.hexdigest())


if __name__ == "__main__":
    args = ArgumentParser(description=__doc__)
    args.add_argument("a", type=Path)
    args.add_argument("b", type=Path, nargs="?")
    args.add_argument("--without-shrink", action="store_true")
    options = args.parse_args()
    if not __debug__:
        args.error("use Python without -O")
    with TemporaryDirectory() as work:
        audit([kit for kit in (options.a, options.b) if kit], Path(work), not options.without_shrink)
