"""Transfer the Nova index arrays to the existing Python semantic checker."""

import struct
from itertools import islice

from syntax01 import Node, prec

NODE = struct.Struct("=5Q")

OPS = "invalid none literal string id unary bind init record field index call binary".split()
KINDS = "invalid var let while loop if return break continue assign do".split()


def canonical(items, lo, hi):
    return "".join(
        "mut " if w == "mut" else str(int(w)) if w.isdecimal() else w
        for w, _ in items[lo:hi]
    )


def decode(items, begin, end, words, literal, *, direct=False):
    """Use only the indices and arities, without a second grammar."""
    stack = []
    for kind, at, data, count, label in words:
        assert 1 <= kind < len(OPS) and begin <= at < end and count <= len(stack)
        op = OPS[kind]
        word, pos = items[at]
        # Records consume child labels. Other short expressions need
        # neither a slice of the stack nor a temporary list of pairs.
        if direct and op != "record" and count <= 2:
            if count == 0:
                args = []
            elif count == 1:
                key, child = stack.pop()
                assert not key
                args = [child]
            else:
                right_key, right = stack.pop()
                left_key, left = stack.pop()
                assert not left_key and not right_key
                args = [left, right]
        else:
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
            args = [literal(at)]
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
            args.insert(0, canonical(items, at, data))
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


def restore(items, heads, stmts, nodes, literal):
    """Recover function bodies from the output alone. Keep end sites for checking."""
    # The complete generator supplies contiguous native rows. Earlier
    # profiles and the Python reference checks still pass a list of tuples.
    packed = isinstance(nodes, bytes)
    if packed:
        words = NODE.iter_unpack(nodes)  # Reject a partial final row up front.
        total = len(nodes) // NODE.size
    else:
        total = len(nodes)
    si = ni = 0
    ends = []
    bodies = {}

    def block(stop):
        nonlocal si, ni
        result = []
        frames = [(stop, result, None)]
        while frames:
            stop, out, closing = frames[-1]
            if si == stop:
                frames.pop()
                if closing is not None:
                    ends.append(closing)
                continue
            kind, at, end, ty, x, y, other, finish = stmts[si]
            si += 1
            assert si <= other <= finish <= stop and at < end < len(items)
            word, pos = items[at]
            op = KINDS[kind]
            assert kind and (kind >= 9 or word == op)
            assert bool(x) or op in ("break", "continue", "loop", "return")
            assert not x or op not in ("break", "continue", "loop")
            assert bool(y) == (op == "assign")
            assert not ty or op in ("var", "let")
            args = []
            for last in (x, y):
                if last:
                    assert ni < last <= total
                    rows = islice(words, last - ni) if packed else nodes[ni:last]
                    args.append(decode(items, at, end, rows, literal, direct=packed))
                    ni = last
            if op in ("var", "let"):
                typ = None
                if ty:
                    assert at + 3 < ty < end and items[at + 2][0] == ":"
                    typ = canonical(items, at + 3, ty)
                    if items[ty - 1][0] == ">=":
                        typ = typ.removesuffix("=")
                args = [items[at + 1][0], typ, *args]
            if op in ("if", "while", "loop"):
                assert op == "if" or other == finish
                left, right = [], []
                frames.append((finish, right, end))
                frames.append((other, left, None))
                args = [args[0] if args else None, left, right]
            else:
                assert si == other == finish
                if op == "return" and not args:
                    args = [None]
                ends.append(end)
            out.append(Node(pos, op, tuple(args)))
        return result

    for name, _, _, _, body, end in heads:
        if body:
            stop = si
            while stop < len(stmts) and stmts[stop][1] < end:
                assert stmts[stop][1] > body
                stop += 1
            bodies[items[name][0]] = block(stop)
    assert si == len(stmts) and ni == total
    if packed:
        assert next(words, None) is None
    return bodies, ends
