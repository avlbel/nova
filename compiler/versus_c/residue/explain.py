"""Show local proofs and refusals for one function, without changing nova01.py."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nova01 import Compiler, Error
from versus_c.residue.lower import Arithmetic, Experiment, decision, literal


class Trace(Arithmetic):
    def __init__(self, comp, k, params, result):
        super().__init__(comp, k, params, result)
        self.events = comp.events.setdefault(k, [])

    def binary(self, node, want):
        value = super().binary(node, want)
        op, left, right = node.args
        if op == "%":
            event = dict(at=node.pos, op="%", type=value.t)
            line = None
            if value.t != "usize":
                event["reason"] = "type"
            else:
                bounds = self.intervals[id(left)]
                event["left_on_success"] = bounds
                if right.op != "literal":
                    event["reason"] = "not_literal"
                else:
                    d = literal(right)
                    plan, reason = decision(bounds, d)
                    event.update(divisor=d, reason=reason)
                    if plan is not None:
                        event["multiples"] = [plan.low, plan.high]
                        emitted = plan.emit(self.operands[id(left)], self.comp.select)
                        expected = f"size_t {value.c} = {emitted};"
                        if self.lines[-1] == expected:
                            line = expected
                        else:
                            event["reason"] = "emitter_shape"
            self.events.append((event, line))
        if op == "+" and value.t == "usize" and left.op == "binary" and left.args[0] == "*":
            event = dict(at=node.pos, op="*+", multiply_at=left.pos)
            a, b = literal(left.args[2]), literal(right)
            line = None
            mul = self.guards.get(id(left))
            add = self.guards.get(id(node))
            if not (a and b):
                event["reason"] = "need_positive_literals"
            elif left.pos != node.pos:
                event["reason"] = "different_sites"
            elif mul is None or add is None:
                event["reason"] = "missing_check"
            elif self.lines[add] or "SIZE_MAX-" not in self.lines[mul]:
                event["reason"] = "emitter_shape"
            else:
                event.update(
                    reason="same_overflow_site", scale=a, bias=b, max_input=f"(SIZE_MAX-{b})/{a}"
                )
                line = self.lines[mul]
            self.events.append((event, line))
        return value


class Explained(Experiment):
    worker = Trace

    def __init__(self, text):
        super().__init__(text, select="offset", affine="combine")
        self.events = {}


def explain(text, name):
    baseline = Compiler(text)
    baseline.build(True)
    c = Explained(text)
    c.build(True)
    if name not in c.info:
        raise ValueError(f"unknown function {name}")
    assert c.info == baseline.info
    rows = []
    for event, line in c.events[name]:
        rows.append(dict(event, emitted=bool(line and line in c.done[name])))
    return dict(
        function=name,
        may_trap=c.info[name]["may_trap"],
        generated_c_changed=c.done[name] != baseline.done[name],
        operations=rows,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("function")
    args = p.parse_args()
    try:
        print(
            json.dumps(explain(args.file.read_text(), args.function), ensure_ascii=False, indent=2)
        )
    except (Error, ValueError) as error:
        p.error(str(error))
