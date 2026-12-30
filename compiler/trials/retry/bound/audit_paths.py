"""Forward enumeration for the small closed fixtures, independent of bound.maximum.

Count increments, including those before resets. Branches need not be feasible.
The checked slot discipline and initial values are assumptions of this audit.
"""
from functools import lru_cache

import bound
import bound_edges
import bound_meter
from syntax01 import Parser


def vectors(text, root, fields):
    functions = Parser(text).parse().functions
    zero = {tuple(0 for _ in fields)}
    sites = {field: [] for field in fields}

    def add(left, right):
        return {tuple(x + y for x, y in zip(a, b, strict=True))
                for a in left for b in right}

    def expression(x):
        op, args = x.op, x.args
        if op in ("literal", "id"):
            return zero
        if op == "field":
            assert args[0].op == "id"
            return zero
        if op == "unary":
            return expression(args[1])
        if op == "binary":
            left = expression(args[1])
            both = add(left, expression(args[2]))
            return left | both if args[0] in ("&&", "||") else both
        assert op == "call" and args[0].op == "id"
        counts = zero
        for arg in args[1]:
            counts = add(counts, expression(arg))
        return add(counts, paths(args[0].args[0]))

    def flow(body, live):
        exits = set()
        for line in body:
            op, args = line.op, line.args
            if op == "if":
                incoming = add(live, expression(args[0]))
                live = set()
                for arm in args[1:]:
                    continuing, returned = flow(arm, incoming)
                    live.update(continuing)
                    exits.update(returned)
            elif op == "return":
                exits.update(add(live, expression(args[0])))
                live = set()
            else:
                assert op in ("let", "var", "assign")
                rhs = args[-1]
                live = add(live, expression(rhs))
                if op != "assign" or args[0].op == "id":
                    continue
                assert args[0].op == "field"
                base, field = args[0].args
                if field not in sites or (rhs.op == "literal" and rhs.args == ("0",)):
                    continue
                assert rhs.op == "binary" and rhs.args[0] == "+"
                read, one = rhs.args[1:]
                assert read.op == "field" and read.args[1] == field
                assert base.op == read.args[0].op == "id" and base.args == read.args[0].args
                assert one.op == "literal" and one.args == ("1",)
                sites[field].append(rhs.pos)
                live = add(live, {tuple(int(f == field) for f in fields)})
        return live, exits

    @lru_cache(None)
    def paths(name):
        live, exits = flow(functions[name][3], zero)
        assert exits and not live
        return exits

    result = paths(root)
    return result, {field: sorted(hits) for field, hits in sites.items()}


def check(text, owner, extra=None):
    _, plan = bound.emit(text, owner, guard=owner == "batch")
    expected = dict.fromkeys(plan["fields"], 1)
    assert expected
    if extra:
        assert expected.keys().isdisjoint(extra)
        expected.update(extra)
    result, sites = vectors(text, plan["root"], tuple(expected))
    maxima = dict(zip(expected, map(max, zip(*result)), strict=True))
    assert maxima == expected, (owner, maxima, expected)
    assert {f: sites[f] for f in plan["fields"]} == plan["sites_by_field"]
    return result, maxima


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    files = bound_meter.m.p.speed.inputs()
    reference = None
    for task in ("batch", "generate"):
        for block in range(6):
            source = bound_meter.m.p.speed.module(task, files[block])
            result, maxima = check(source, task)
            assert len(result) == 8 and (reference is None or (result, maxima) == reference)
            reference = result, maxima
            print(task, block, len(result), "vectors", maxima)
    result, maxima = check(bound_edges.PROGRAM, "run", {"repeats": 2, "offset": 1, "ticks": 1})
    assert len(result) == 6
    print("run", len(result), "vectors", maxima)
