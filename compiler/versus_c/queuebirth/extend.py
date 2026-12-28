"""Experimental Birth selection on the already checked Local subset."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0, str(HERE.parents[1]))
from compact01 import Plan, capacity_guard, packing_saves_space, writes
from diagnostics01 import all_nodes as nodes
from compiler01 import Compiler, Error

MODES = ("regular", "local", "birth", "packed")


def successor(expr, counter):
    if expr.op != "binary" or expr.args[0] != "+":
        return False
    _, left, right = expr.args
    return (left.op == "id" and left.args == (counter,) and
            right.op == "literal" and right.args == ("1",))


def creation_once(rows, create, counter):
    """Only direct statements and if arms, never loop bodies or conditions."""
    blocks = [rows]
    while blocks:
        current = set()
        for row in blocks.pop():
            if row.op == "if":
                blocks.extend(row.args[1:])
            if row.op in ("let", "var", "assign", "do") and row.args[-1] is create:
                record = create.args[1][0]
                value = dict(record.args[1])["id"]
                return successor(value, counter) or (
                    value.op == "id" and value.args[0] in current)
            # Do not propagate a fact across a conditional or nested write.
            current.difference_update(writes(row))
            if row.op in ("var", "let") and successor(row.args[2], counter):
                current.add(row.args[0])
            elif (row.op == "assign" and row.args[0].op == "id"
                  and successor(row.args[1], counter)):
                current.add(row.args[0].args[0])
    return False


def safe_counter(params, body, plan):
    """Local has excluded references, set_id, arbitrary calls and shadowing."""
    creates = [node for node in nodes(body)
               if node.op == "call" and node.args[0].op == "field"
               and node.args[0].args[1] == "create"]
    if len(creates) != 1:
        return False
    for loop in body:
        if loop.op != "while":
            continue
        condition, rows, _ = loop.args
        if not rows or condition.op != "binary" or condition.args[0] != "<":
            continue
        _, left, right = condition.args
        if left.op != "id" or right.op != "id":
            continue
        i, n = left.args[0], right.args[0]
        if params.get(n) != "usize" or n not in plan.bounds or n in writes(body):
            continue
        step = rows[-1]
        if not (step.op == "assign" and step.args[0].op == "id"
                and step.args[0].args == (i,) and successor(step.args[1], i)):
            continue
        if i in writes(rows[:-1]) or any(x.op == "continue" for x in nodes(rows)):
            continue
        if creation_once(rows[:-1], creates[0], i):
            return True
    return False


class Extended(Compiler):
    """Keep the original dispatch, capacity accounting and all other plans."""
    def __init__(self, source, mode):
        if mode not in MODES:
            raise ValueError(mode)
        super().__init__(source, compact=mode != "regular")
        self.mode = mode

    def _store_plan(self, k):
        if k in self._store_plans or self.mode in ("regular", "local"):
            return super()._store_plan(k)
        plan = super()._store_plan(k)
        _, params, _, body = self.fns[k]
        if plan is None or plan.layout != "Local" or not safe_counter(params, body, plan):
            return plan
        entity = plan.entity
        result = Plan(entity, plan.bounds, "Birth")
        if self.mode == "packed" and packing_saves_space(self.records[entity], entity):
            store = next(node for node in nodes(body)
                         if node.op == "init" and node.args[0] == f"Store<{entity}>")
            guard = capacity_guard(store.args[1], params)
            if guard is not None:
                result = Plan(entity, plan.bounds, "Birth48", guard)
        self._store_plans[k] = result
        return result


def emit(source, mode):
    compiler = Extended(source, mode)
    return compiler.build(True), compiler.info


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    try:
        code, info = emit(args.source.read_text(encoding="utf-8"), args.mode)
    except Error as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.report:
        print(json.dumps(info, sort_keys=True))
    else:
        print(code, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
