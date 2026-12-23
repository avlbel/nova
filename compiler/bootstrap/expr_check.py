"""B3. Reconstruct the reference AST from the Nova postorder stream."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from itertools import product
from pathlib import Path
import random
import struct
import subprocess as sp
import tempfile

import fields_check as f
import headers_check as h
import literals_check as lit
import names_check as names
import verify as v
from syntax01 import Node, prec

REPLY = struct.Struct("<6Q")
NODE = struct.Struct("<5Q")
OPS = "invalid none literal string id unary bind init record field index call binary".split()


def program():
    return lit.program() + (v.HERE / "expr.nova").read_text()


def failure(p, err):
    cases = {
        f"expected {word!r}, got {p.tok!r}": num
        for num, word in ((16, "("), (19, "="), (20, ")"))
    }
    cases.update({"invalid UTF-8 string literal": 21, "chained comparison": 22})
    if err.message in cases:
        assert err.code == "E_SYNTAX" and err.pos == p.pos and not err.related
        status, first = cases[err.message], 0
    else:
        status, first = f.failure(p, err, p.original, ())
    split = p.original[p.i][0] != p.tok
    if split:
        assert p.original[p.i][0] == ">=" and p.tok == "=" and status in (5, 16)
    return status, p.i, first, split


class Observe(v.Parser):
    def __init__(self, s):
        super().__init__(s)
        self.original = self.items.copy()
        self.groups = []
        self.depth = 0

    def expr(self, level=1, condition=False):
        start = self.i
        if not self.depth:
            assert level == 1
            self.high = 0
            self.deepest = start
        if self.depth > self.high:
            self.high = self.depth
            self.deepest = start
        self.depth += 1
        try:
            tree = super().expr(level, condition)
        except v.Error as err:
            if self.depth == 1:
                self.groups.append(
                    (
                        start,
                        condition,
                        failure(self, err),
                        None,
                        self.high,
                        self.deepest,
                    )
                )
            raise
        finally:
            self.depth -= 1
        if not self.depth:
            self.groups.append(
                (start, condition, (0, self.i, 0, False), tree, self.high, self.deepest)
            )
        return tree


def decode(items, begin, end, words):
    """Use only the indices and arities, without a second grammar."""
    stack = []
    for kind, at, data, count, label in words:
        assert 1 <= kind < len(OPS) and begin <= at < end and count <= len(stack)
        op = OPS[kind]
        word, pos = items[at]
        children = stack[len(stack) - count :]
        del stack[len(stack) - count :]
        args = [x for _, x in children]
        if op != "record":
            assert not any(key for key, _ in children)
        if op not in ("unary", "init", "field", "binary"):
            assert data == 0
        if op == "none":
            assert not count and word == "none"
        elif op in ("literal", "id"):
            assert not count
            args = [word]
        elif op == "string":
            assert not count
            ok, value = lit.oracle(word, pos)
            assert ok
            args = [value]
        elif op == "unary":
            assert count == 1 and data in (at + 1, at + 2) and data < end
            if data == at + 2:
                assert word == "&" and items[at + 1][0] == "mut"
                word = "&mut "
            args.insert(0, word)
        elif op == "bind":
            assert count == 1 and word == "let"
            args.insert(0, items[at + 1][0])
        elif op == "init":
            assert at < data < end and items[data][0] == "("
            args.insert(0, f.canonical(items, at, data))
        elif op == "record":
            assert all(at < key < end for key, _ in children)
            args = [word, [(items[key][0], x) for key, x in children]]
        elif op == "field":
            assert count == 1 and at < data < end and items[data - 1][0] == "."
            args.append(items[data][0])
        elif op == "index":
            assert count == 2
        elif op == "call":
            assert count
            args = [args[0], args[1:]]
        elif op == "binary":
            assert count == 2 and at < data < end and items[data][0] in prec
            args.insert(0, items[data][0])
        stack.append((label, Node(pos, op, tuple(args))))
    ((label, tree),) = stack
    assert label == 0
    return tree


def examples():
    for a, b in product(prec, repeat=2):
        yield f"x {a} y {b} z", False
    for s in (
        "",
        " ",
        "a",
        "none",
        "false",
        "xyz",
        "int",
        "_",
        "0",
        "9223372036854775808",
        "٣",
        "٢٣",
        "²",
        "🐢",
        '"\\ud83d\\ude42"',
        '"\\uDBFF"',
        '"\\x41" +',
        '"unfinished',
        '"x"',
        '"\t"',
        "()",
        "x[",
        "x[]",
        "x[]()",
        "x()()",
        "(a+b).k[i](x, y).z",
        "x() = 0",
        "x(a,)",
        "x(a, b c)",
        "x.fn",
        "X{}",
        "X{a:1,a:2}",
        "X{a:1,}",
        "X { x:\r\n y }",
        "X {x: f(1)\n ,\ny: Y{a:a}\n}",
        "x {",
        "let x = y && a",
        "let x == a",
        "let b = f(x) || !let c = y",
        "let if = x",
        "if x",
        "a < b <= c +",
        "a < b && b < c",
        "(x < y) < z",
        "!!-x",
        "&mut &y",
        "&&a",
        "Store<T>(n)",
        "Store<T>()",
        "Array<i32>(0)",
        "Array<i32>=",
        "Store<Link<F>=>()",
        "Array<int[2..1]>()",
        "Array<int[2..1>()",
        "Pool<&mut X?>().read(i)",
        "Link<T>()",
        "x.0",
        "(x",
        "a[2)",
        "x(y]",
        "1 //z\n+2",
        "x + (y\n*3)",
        "foo(X{a:1}, (b+c))",
    ):
        yield s, False
        yield s, True
    yield "f(" + ",".join(f"x{i}" for i in range(4096)) + ")", False


def fuzz(count, seed):
    rng = random.Random(seed)
    atoms = [
        "0",
        "001",
        "X",
        "x",
        "foo",
        "true",
        "none",
        "a9",
        '"x"',
        r'"\n"',
        r'"\ud800"',
        "٢",
        "Array<i32>()",
        "Store<T>(n)",
        "T{}",
        "X{a:1}",
    ]
    edits = [
        "\n",
        "",
        "()",
        " ",
        "\r\n",
        "[]",
        "<=",
        ">=",
        "?",
        '"',
        "💡",
        "//",
        "\t",
        "let ",
        ",",
        ":",
        "]",
        "}",
        "mut ",
        "fn",
        "0",
        "==",
        "!",
        "(",
        "{",
    ]
    ops = list(prec)

    def term(n):
        k = rng.randrange(12) if n else 0
        if k < 2:
            return rng.choice(atoms)
        x = term(n - 1)
        if k == 2:
            return rng.choice(("-", "!", "&", "&mut ", "let t = ")) + x
        if k == 3:
            return "(" + x + ")"
        if k == 4:
            return x + ".a"
        if k == 5:
            return "f(" + x + ",a)"
        y = term(n - 1)
        if k == 6:
            return x + "[" + y + "]"
        if k == 7:
            return "X { a: " + x + ",\n b: " + y + " }"
        return x + " " + rng.choice(ops) + " " + y

    for _ in range(count):
        s = term(rng.randrange(1, 6))
        if rng.randrange(2):
            i = rng.randrange(len(s) + 1)
            s = s[:i] + rng.choice(edits) + s[i + rng.randrange(5) :]
        yield s, bool(rng.randrange(2))


class Audit:
    def __init__(self, runners):
        self.runners = runners
        self.raw = bytearray()
        self.requests = []
        self.src = hashlib.sha256()
        self.out = hashlib.sha256()
        self.count = Counter()

    def flush(self):
        if not self.requests:
            return
        data = None
        for key, exe in self.runners.items():
            p = sp.run([exe], input=self.raw, capture_output=True, timeout=60)
            assert p.returncode == 0 and not p.stderr, (
                key,
                p.returncode,
                p.stderr[:600],
            )
            if data is None:
                data = p.stdout
            else:
                assert data == p.stdout, (key, "different stream")
        offset = 0
        for s, items, groups in self.requests:
            high = 0
            for start, _, step, tree, depth, _ in groups:
                high = max(high, depth)
                row = REPLY.unpack_from(data, offset)
                offset += REPLY.size
                assert step == row[:4] and row[5] == high, (
                    s[:200],
                    start,
                    step,
                    high,
                    row,
                )
                stop = offset + row[4] * NODE.size
                words = NODE.iter_unpack(data[offset:stop])
                if isinstance(tree, bytes):
                    assert data[offset:stop] == tree
                elif tree is None:
                    assert offset == stop
                else:
                    actual = decode(items, start, step[1], words)
                    assert actual == tree, (s[:200], start, tree, actual)
                offset = stop
        assert offset == len(data)
        self.src.update(self.raw)
        self.out.update(data)
        self.requests.clear()
        self.raw.clear()

    def send(self, s, items, groups, limit, levels):
        raw = s.encode()
        self.raw.extend(f.REQ.pack(len(raw), len(groups), limit, levels))
        self.raw.extend(raw)
        for start, cond, *_ in groups:
            self.raw.extend(f.LIST.pack(start, cond))
        self.requests.append((s, items, groups))
        self.count["calls"] += 1
        if len(self.requests) >= 1024 or len(self.raw) > 1000000:
            self.flush()

    def doc(self, s, condition=None, limits=False):
        p = Observe(s)
        try:
            if condition is None:
                p.parse()
            else:
                p.expr(condition=condition)
        except v.Error:
            pass
        self.count["files"] += 1
        if not p.groups:
            return
        n = len(p.original)
        total = 0
        for start, cond, step, tree, depth, deepest in p.groups:
            self.count[f"status{step[0]}"] += 1
            if tree is None:
                continue
            count = sum(1 for _ in nodes(tree))
            total += count
            self.count["nodes"] += count
            if limits:
                root = next(
                    i for i in range(start, step[1]) if p.original[i][1] == tree.pos
                )
                row = (start, cond, (9, root, 0, False), None, depth, 0)
                self.send(s, p.original, [row], count - 1, depth)
                if depth:
                    row = (start, cond, (9, deepest, 0, False), None, depth - 1, 0)
                    self.send(s, p.original, [row], count, depth - 1)
        cap = n if p.groups[-1][2][0] else total
        self.send(s, p.original, p.groups, cap, max(g[4] for g in p.groups))

    def deep(self, depth):
        for op in ("(", "!"):
            s = op * depth + "0" + (")" * depth if op == "(" else "")
            p = v.Parser(s)
            try:
                p.expr()
            except RecursionError:
                print("reference recursion limit", op, depth, flush=True)
            data = NODE.pack(2, depth, 0, 0, 0)
            if op == "!":
                data += b"".join(
                    NODE.pack(5, i, i + 1, 1, 0) for i in reversed(range(depth))
                )
            row = (0, False, (0, len(s), 0, False), data, depth, 0)
            self.send(s, p.items, [row], len(data) // NODE.size, depth)

    def report(self):
        self.flush()
        print(
            dict(sorted(self.count.items())),
            self.src.hexdigest(),
            self.out.hexdigest(),
            flush=True,
        )


def nodes(tree):
    if isinstance(tree, Node):
        yield tree
        yield from nodes(tree.args)
    elif isinstance(tree, (tuple, list)):
        for item in tree:
            yield from nodes(item)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--mutate", action="store_true")
    p.add_argument("--random", type=int, default=2000)
    p.add_argument("--seed", type=int, default=2309)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = names.build(
            Path(work), args.smoke, args.sanitize, program, "expr_probe.c"
        )
        audit = Audit(runners)
        if args.mutate:
            for s in h.mutations():
                audit.doc(s)
        else:
            if not args.smoke:
                for _, s in v.corpus():
                    audit.doc(s)
                audit.report()
            audit.doc(program())
            audit.doc(h.program())
            for s, cond in examples():
                audit.doc(s, cond, True)
            audit.deep(1024 if args.smoke else 32768)
            audit.report()
            for i, (s, cond) in enumerate(
                fuzz(100 if args.smoke else args.random, args.seed), 1
            ):
                audit.doc(s, cond)
                if i % 100000 == 0:
                    print(i, flush=True)
        audit.report()


if __name__ == "__main__":
    main()
