"""Experimental structural lowering for Nova 0.1 libraries. No installed CLI changes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from flow01 import Keep, require, rows
from ir01 import Frontend, _analyze_local, _graphs
from propagate01 import Local, Output
from selection01 import read, step, zero


def recognize(ir, module):
    """Only direct bindings, no reassignment of either descriptor or of the index."""
    require(ir.f.comp.program is module.program, "revision")
    params = [op for op in ir.ops if op.op == "param"]
    require(len(params) == 2 and ir.result == "usize", "signature")
    source, dest = sorted(params, key=lambda p: p.type)
    require(source.type == "&Array<usize>" and dest.type == "&mut Array<usize>", "access")
    top = rows(ir, 0)
    require(len(top) == 3, "statements")
    index, loop, result = top
    require(zero(ir, index) and loop.op == "while", "counter")
    require(result.op == "return" and len(result.inputs) == 1
            and read(ir.inputs(result)[0], index), "return")
    (test,) = ir.inputs(loop)
    require(test.op == "binary" and test.tag == "<", "comparison")
    left, bound = ir.inputs(test)
    require(read(left, index) and bound.op == "field" and bound.tag == "len"
            and read(ir.inputs(bound)[0], source)
            and test.less_than_len == (index.id, source.id), "extent")
    body = rows(ir, loop.regions[0])
    require(len(body) == 2 and all(v.op == "assign" for v in body), "body")
    update, target = ir.inputs(body[1])
    require(read(target, index) and step(ir, update, index), "step")
    call, store = ir.inputs(body[0])
    require(store.op == "index" and store.root == dest.id, "destination")
    base, slot = ir.inputs(store)
    require(read(base, dest) and read(slot, index), "destination index")
    require(call.op == "call" and len(call.inputs) == 1 and call.tag in module.fns, "call")
    _, args, ret, _ = module.fns[call.tag]
    require(list(args.values()) == ["usize"] and ret == "usize", "helper type")
    (load,) = ir.inputs(call)
    require(load.op == "index" and load.root == source.id and load.guard == test.id
            and load.proof == "guard", "source index")
    base, slot = ir.inputs(load)
    require(read(base, source) and read(slot, index), "source binding")
    return dict(source=source.tag, destination=dest.tag, helper=call.tag,
                check=store.site, limit=test.site)


def prefix(source, destination, helper, check):
    # The assignment evaluates its RHS before the destination bounds check.
    # No pointer arithmetic for an empty prefix. Preserve sequential stores.
    return f"""size_t n = v_{source}->len, m = v_{destination}->len;
size_t *src = v_{source}->data, *dst = v_{destination}->data;
size_t limit = n < m ? n : m;
for (size_t i = 0; i < limit; ++i) {{
    dst[i] = fn_{helper}(src[i]);
}}
if (limit < n) {{
    (void)fn_{helper}(src[limit]);
    (void)index_of(limit, m, "{check}");
}}
return n;"""


class Quotient(Local):
    def __init__(self, *args):
        super().__init__(*args)
        self.operands = {}

    def value(self, x, want=None, **kw):
        v = super().value(x, want, **kw)
        self.operands[id(x)] = v.c
        return v

    def binary(self, x, want):
        answer = super().binary(x, want)
        op, lhs, rhs = x.args
        if op != "/" or answer.t != "usize" or rhs.op != "literal":
            return answer
        lo, hi = self.intervals[id(lhs)]
        divisor = int(rhs.args[0])
        if not (0 <= lo <= hi < 2**32 and 0 < divisor < 2**32 and divisor & (divisor - 1)):
            return answer
        if self.intervals[id(rhs)] != (divisor, divisor):
            return answer
        a, b = self.operands[id(lhs)], self.operands[id(rhs)]
        # Fail closed if the ordinary generator no longer emits a single division here.
        head = f"size_t {answer.c} = "
        if self.lines[-1] == head + f"{a} / {b};":
            self.lines[-1] = head + f"(uint32_t)({a}) / (uint32_t)({b});"
            self.comp.divisions[self.function_name].append(
                dict(site=x.pos, numerator=[lo, hi], divisor=divisor))
        return answer


class Maps(Output):
    def prepare(self, graphs):
        self.decisions, self.divisions = {}, {}
        if set(graphs) != set(self.fns) or any(
            g.f.comp.program is not self.program or g.f.function_name != k
            for k, g in graphs.items()
        ):
            self.decisions = {k: dict(applied=False, reason="revision") for k in self.fns}
            return
        usage = Counter(op.tag for g in graphs.values() for op in g.ops if op.op == "call")
        for name, ir in graphs.items():
            try:
                require(self._store_plan(name) is None, "compact_store")
                info = recognize(ir, self)
                helper = info["helper"]
                require(usage[helper] == 1 and self._store_plan(helper) is None, "shared helper")
            except Keep as exc:
                self.decisions[name] = dict(applied=False, reason=str(exc))
            else:
                self.decisions[name] = info
                self.divisions[helper] = []

    def checked_function(self, k, params, ret, body):
        self.local_class = Quotient if k in self.divisions else Local
        f = super().checked_function(k, params, ret, body)
        info = self.decisions[k]
        if "helper" in info:
            sites = self.divisions[info["helper"]]
            if sites:
                f.lines[:] = [prefix(info["source"], info["destination"], info["helper"], info["check"])]
                info.update(applied=True, divisions=sites)
            else:
                info.update(applied=False, reason="no eligible division")
        return f


def lower(source):
    """Mirror only the ordinary compact IR library pipeline, with fresh identities."""
    front = Frontend(source, compact=False)
    front.typed, front.functions = {}, {}
    front.build(library=True)
    output = Maps(source, compact=True, _parsed=front.program)
    output.narrow, output.trace, output.plans = Counter(), {}, {}
    output.eliminate, output.lookup = True, {}
    graphs = {}
    for name, ir, plan in _graphs(front, 128):
        graphs[name] = ir
        output.plans[name] = plan
        if output._store_plan(name) is None:
            _analyze_local(ir, plan, True, True)
    output.prepare(graphs)
    return output.build(library=True), output.decisions


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--emit-c", action="store_true")
    args = parser.parse_args()
    unit, decisions = lower(args.source.read_text())
    print(unit if args.emit_c else json.dumps(decisions, indent=2))
