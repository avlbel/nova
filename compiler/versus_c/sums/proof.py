"""Opt-in loop versioning for one bounded usize accumulation. No changes to ir01."""
from collections import Counter
from dataclasses import dataclass

from flow01 import Keep, loop, rows
from ir01 import optimize
from lookup01 import literal_var
from propagate01 import Output

MAX = 2**64 - 1
SHAPE = {"param", "literal", "id", "field", "index", "binary", "call",
         "var", "let", "assign", "return", "while"}


@dataclass(frozen=True)
class Bound:
    argument: str
    upper: int
    site: str

    @property
    def limit(self):
        return MAX//self.upper


def recognize(ir):
    params = [v for v in ir.ops if v.op == "param"]
    if len(params) != 1 or params[0].type != "&Array<usize>" or ir.result != "usize":
        return
    top = rows(ir, 0)
    if [v.op for v in top] != ["var", "var", "while", "return"]:
        return
    a, b, walk, end = top
    if any(not literal_var(ir, v) or int(ir.inputs(v)[0].tag) != 0 for v in (a, b)):
        return
    try:
        info = loop(ir, walk)
    except Keep:
        return
    if info.array != params[0].id or info.counter not in (a.id, b.id):
        return
    total = a if b.id == info.counter else b
    result, = ir.inputs(end)
    if result.op != "id" or result.root != total.id:
        return
    *bindings, write, step = info.body
    if any(v.op != "let" or v.type != "usize" for v in bindings):
        return
    if write.op != "assign" or write.root != total.id:
        return
    add, dest = ir.inputs(write)
    if dest.op != "id" or add.op != "binary" or add.tag != "+" or add.risks != ("overflow",):
        return
    left, right = ir.inputs(add)
    if right.op == "id" and right.root == total.id:
        left, right = right, left
    if left.op != "id" or left.root != total.id or right.type != "usize" or not right.interval:
        return
    if sum(v.op == "id" and v.root == total.id for v in ir.ops) != 3:
        return
    lo, hi = right.interval
    if not 0 <= lo <= hi or not 1 < hi < MAX:
        return
    # Only the counted loop itself has a separate proof of progress.
    for v in ir.ops:
        if v.op not in SHAPE or (v is not walk and v.may_diverge) or (v is not add and v.risks):
            return
        if v.op == "call" and (not v.total_call or v.type != "usize" or
                               any(x.type != "usize" for x in ir.inputs(v))):
            return
        if "*" in v.writes:
            return
    return Bound(params[0].tag, hi, add.site), ir.sites[add.id]


class Guarded(Output):
    def checked_function(self, name, params, ret, body):
        f = super().checked_function(name, params, ret, body)
        found = recognize(self.graphs[name])
        if not found:
            return f
        bound, site = found
        positions = [i for i, key in f.arithmetic_sites.items() if key == site and f.lines[i]]
        if len(positions) != 1:
            return f
        # The fast copy returns unconditionally. The complete original follows it.
        fast = f.lines.copy()
        fast[positions[0]] = ""
        guard = f"if (v_{bound.argument}->len <= UINT64_C({bound.limit})) {{"
        f.lines = ['_Static_assert(SIZE_MAX == UINT64_MAX, "requires 64-bit usize");',
                   guard, *fast, "}", *f.lines]
        self.accepted[name] = bound
        return f


def generate(src):
    base, graphs = optimize(src)
    out = Guarded(src, compact=False)
    out.program, out.fns = base.program, base.fns
    out.records, out.entities = base.records, base.entities
    out.narrow, out.trace, out.plans = Counter(), {}, base.plans
    out.eliminate, out.lookup = True, {}
    out.graphs, out.accepted = graphs, {}
    return out.build(True), out.accepted
