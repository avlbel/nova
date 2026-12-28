"""Experimental single-loop lowering from checked local IR. Linux, LP64, flat addresses."""
import argparse
from dataclasses import dataclass
import json
import operator
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from flow01 import Keep, require, rows
from ir01 import optimize
from propagate01 import Output
from selection01 import read, step, zero

MODES = ("safe", "carry", "peel", "reload")


def length_guards(ir, loop, index, bindings):
    test, = ir.inputs(loop)
    require(test.op == "binary" and test.tag == "&&", "two bounds")
    guards = {}
    for cond in ir.inputs(test):
        require(cond.op == "binary" and cond.tag in ("<", ">"), "strict")
        left, right = ir.inputs(cond)
        i, bound = (left, right) if cond.tag == "<" else (right, left)
        require(read(i, index) and bound.op == "field" and bound.tag == "len", "length")
        base, = ir.inputs(bound)
        require(base.op == "id" and base.root in bindings
                and cond.less_than_len == (index.id, base.root), "length binding")
        guards[base.root] = cond.id
    require(guards.keys() == bindings, "coverage")
    return guards


def element(ir, node, array, index, guards):
    require(node.op == "index" and node.root == array.id and node.type == "usize"
            and node.proof == "guard" and node.guard == guards[array.id], "guarded index")
    base, key = ir.inputs(node)
    require(read(base, array) and read(key, index), "element")


def word(node, names):
    require(node.type == "usize" and not node.risks, "word")
    if node.op == "literal":
        require(0 <= int(node.tag) < 2**64, "literal")
        return f"UINT64_C({int(node.tag)})"
    require(node.op == "id" and node.root in names, "binding")
    return names[node.root]


def literal_zero(node):
    return node.op == "literal" and node.type == "usize" and node.tag == "0"


CMP = {"<": operator.lt, ">": operator.gt, "==": operator.eq, "!=": operator.ne,
       "<=": operator.le, ">=": operator.ge}


def condition(ir, node, names, index, positive=None, depth=0):
    """Only total expressions. Fold the test i>0 after splitting off i=0."""
    require(depth < 48 and node.op == "binary" and node.type == "bool", "condition")
    a, b = ir.inputs(node)
    op = node.tag
    if op in ("&&", "||"):
        left = condition(ir, a, names, index, positive, depth+1)
        right = condition(ir, b, names, index, positive, depth+1)
        if left in ("0", "1"):
            return right if (left == "1") == (op == "&&") else left
        if right in ("0", "1"):
            return left if (right == "1") == (op == "&&") else right
    else:
        require(op in CMP, "comparison")
        left, right = word(a, names), word(b, names)
        if positive is not None:
            # Any positive unsigned index has the same comparison to zero.
            if read(a, index) and literal_zero(b):
                return str(int(CMP[op](int(positive), 0)))
            if read(b, index) and literal_zero(a):
                return str(int(CMP[op](0, int(positive))))
    return f"({left} {op} {right})"


@dataclass(frozen=True)
class Loop:
    src: str
    dst: str
    family: str
    sites: tuple
    test: str
    yes: str
    no: str
    first: str = ""
    later: str = ""


def recognize(ir):
    params = [p for p in ir.ops if p.op == "param"]
    inputs = [p for p in params if p.type == "&Array<usize>"]
    outputs = [p for p in params if p.type == "&mut Array<usize>"]
    names = {p.id: "v_"+p.tag for p in params if p.type == "usize"}
    require(len(inputs) == len(outputs) == 1 and len(names)+2 == len(params)
            and ir.result == "usize", "signature")
    src, dst = inputs[0], outputs[0]

    top = rows(ir, 0)
    require(len(top) == 4, "block")
    a, b, loop, result = top
    require(zero(ir, a) and zero(ir, b) and loop.op == "while", "initialization")
    require(result.op == "return" and len(result.inputs) == 1, "return")
    ret, = ir.inputs(result)
    index, state = (a, b) if read(ret, a) else (b, a)
    require(read(ret, index), "result binding")
    guards = length_guards(ir, loop, index, {src.id, dst.id})

    body = rows(ir, loop.regions[0])
    require(len(body) == 4, "body")
    cur, branch, update, advance = body
    require(cur.op == "let" and cur.type == "usize" and branch.op == "if"
            and update.op == advance.op == "assign", "statements")
    add, dest = ir.inputs(advance)
    require(read(dest, index) and step(ir, add, index), "advance")
    load, = ir.inputs(cur)
    element(ir, load, src, index, guards)
    names.update({index.id: "i", state.id: "s", cur.id: "x"})
    pred, = ir.inputs(branch)
    test = condition(ir, pred, names, index)

    rhs, target = ir.inputs(update)
    carry = read(target, state)
    if carry:
        require(read(rhs, cur), "previous word")
    else:
        element(ir, target, dst, index, guards)
        require(read(rhs, state), "write after reset")

    # No extra statements, calls, borrowed locals, jumps or nested writes.
    # In the reset case s <= i on entry, hence s+1 <= i+1 <= min(n,m).
    values, sites = [], [add.id]
    for region in branch.regions:
        arm = rows(ir, region)
        require(len(arm) == 1 and arm[0].op == "assign", "single assignment")
        value, dest = ir.inputs(arm[0])
        if carry:
            element(ir, dest, dst, index, guards)
            values.append("i + 1" if step(ir, value, index) else word(value, names))
        else:
            require(read(dest, state), "accumulator")
            if step(ir, value, state):
                sites.append(value.id)
                values.append("s + 1")
            else:
                require(literal_zero(value), "reset")
                values.append("0")
    common = ("v_"+src.tag, "v_"+dst.tag)
    if carry:
        first = condition(ir, pred, names, index, False)
        later = condition(ir, pred, names, index, True)
        require(first in ("0", "1") and first != later, "initial guard")
        return Loop(*common, "previous", tuple(sites), test, *values, first, later)
    require(len(sites) == 2, "one increment")
    return Loop(*common, "reset", tuple(sites), test, *values)


def emit(loop, mode):
    start = f"""_Static_assert(sizeof(size_t)==8, "LP64");
size_t n = {loop.src}->len;
if (!n) return 0;
size_t m = {loop.dst}->len;
if (!m) return 0;
size_t *src = {loop.src}->data, *dst = {loop.dst}->data;
size_t end = n < m ? n : m;
size_t s = 0;"""
    expr = f"{loop.test} ? {loop.yes} : {loop.no}"
    if loop.family == "reset":
        return start + f"""
for (size_t i = 0; i < end; ++i) {{
    size_t x = src[i];
    s = {expr};
    dst[i] = s;
}}
return end;"""
    if mode == "carry":
        return start + f"""
for (size_t i = 0; i < end; ++i) {{
    size_t x = src[i];
    dst[i] = {expr};
    s = x;
}}
return end;"""

    initial = loop.yes if loop.first == "1" else loop.no
    prefix = f"""
{{
    size_t i = 0, x = src[0];
    dst[0] = {initial};
    s = x;
}}"""
    body = f"dst[i] = {loop.later} ? {loop.yes} : {loop.no};"
    tail = f"""
for (size_t i = 1; i < end; ++i) {{
    size_t x = src[i];
    {body}
    s = x;
}}
return end;"""
    if mode == "peel":
        return start + prefix + tail

    # Valid, contiguous arrays in a flat address space. Avoid multiplication
    # overflow, relational comparisons or subtraction of unrelated C pointers.
    # The peeled first store can change src[0] on the overlapping path, where
    # the loop must instead use the word captured before the store.
    return start + prefix + f"""
uintptr_t nova_a = (uintptr_t)src, nova_b = (uintptr_t)dst;
uintptr_t diff = nova_a < nova_b ? nova_b - nova_a : nova_a - nova_b;
if (diff / sizeof(size_t) >= end) {{
    for (size_t i = 1; i < end; ++i) {{
        size_t s = src[i-1], x = src[i];
        {body}
    }}
    return end;
}}""" + tail


class NeighborOutput(Output):
    def prepare(self, graphs):
        self.decisions = {}
        self.loops = {}
        for name, ir in graphs.items():
            try:
                require(ir.f.comp.program is self.program and ir.f.function_name == name,
                        "revision")
                require(self._store_plan(name) is None, "compact store")
                loop = recognize(ir)
            except Keep as exc:
                self.decisions[name] = dict(applied=False, reason=str(exc))
                continue
            self.loops[name] = loop
            self.decisions[name] = dict(applied=True, family=loop.family,
                                        sites=[ir.ops[i].site for i in loop.sites])
            if self.mode == "safe":
                self.plans[name].safe.update(ir.sites[i] for i in loop.sites)

    def checked_function(self, k, params, ret, body):
        result = super().checked_function(k, params, ret, body)
        if k in self.loops and self.mode != "safe":
            result.lines[:] = [emit(self.loops[k], self.mode)]
        return result


def generate(text, mode):
    if mode not in MODES:
        raise ValueError(mode)

    class Backend(NeighborOutput):
        pass
    Backend.mode = mode
    out, _ = optimize(text, compact=True, library=True, _output=Backend)
    return out.build(True), out.decisions


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("mode", choices=MODES)
    p.add_argument("--emit-c", action="store_true")
    args = p.parse_args()
    unit, decisions = generate(args.source.read_text(), args.mode)
    print(unit if args.emit_c else json.dumps(decisions, indent=2))
