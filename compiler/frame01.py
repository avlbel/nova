"""An optional frame-free arm for an already checked stream pipeline."""

from flow01 import Keep, require
from lookup01 import fuse, literal_var
from compiler01 import ctype
from propagate01 import ARRAY, Local, Output


class SplitLocal(Local):
    def __init__(self, *args):
        super().__init__(*args)
        self.releases = []

    def close(self, value):
        start = len(self.lines)
        super().close(value)
        self.releases.append((start, len(self.lines)))


def eligible(ir, plan, f):
    """Only skip an unobservable open/close of a single, unused root frame."""
    require(ir.pipeline, "no stream pair")
    first, second, p = ir.pipeline
    require(
        not (first.scope or p.filtered or p.reset or p.guards), "conditional pipeline"
    )
    buf = p.buffer
    require(buf.type == ARRAY and plan.array == [buf.id], "storage")
    require(ir.result in ("usize", "bool", "i32"), "non-scalar return")
    require(not any(v.op in ("unary", "call") for v in ir.ops), "borrow or call")
    require(
        f.placement == [dict(site=buf.site, type=ARRAY, above=None)]
        and len(f.releases) == 1
        and not any(k != buf.id and data["owner"] for k, data in ir.lifetimes.items()),
        "frame lifetime",
    )
    top = ir.regions[0]
    require(
        top[0] == buf.id
        and top[-2] == second.id
        and ir.ops[top[-1]].op == "return"
        and all(literal_var(ir, ir.ops[i]) for i in top[1 : top.index(first.id)]),
        "function structure",
    )

    # Account for the exact receiver identities removed by forwarding, including
    # the loop condition. No use may survive in the suffix or a nested expression.
    (test,) = ir.inputs(second)
    require(test.less_than_len == (p.consumer[-1].root, buf.id), "partial traversal")
    (push,) = ir.inputs(p.action)
    uses = {push.inputs[0], *(v.inputs[0] for v in p.reads)}
    for arg in ir.inputs(test):
        if arg.op == "field" and arg.tag == "len" and arg.root == buf.id:
            uses.add(arg.inputs[0])
    require(
        len(uses) == 2 + len(p.reads) and set(ir.uses[buf.id]) == uses,
        "other buffer use",
    )
    return p


class SplitOutput(Output):
    local_class = SplitLocal

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.slow = {}
        self.decisions = {}

    def emit_fusion(self, name, f):
        ir = self.lookup[name]
        try:
            p = eligible(ir, self.plans[name], f)
        except Keep as e:
            self.decisions[name] = dict(applied=False, keep=str(e))
            return super().emit_fusion(name, f)

        _, params, ret, _ = self.fns[name]
        call = ", ".join("v_" + x for x in params)
        symbol = "nova_slow_" + name
        hot = []

        def capture(start, stop, declarations, fast):
            left, right = f.statement_lines[ir.sites[p.buffer.id]]
            ((close, end),) = f.releases
            if not (left <= right <= start and stop <= close <= end):
                return
            # A ready first lane is exactly the lane root() would select.
            # Otherwise let the original function do every check in order.
            hot.extend(f.lines[:left])
            hot.append(f"NStack *nova_lane=&lanes_{f.ct(ARRAY)}[0];")
            hot.append(
                "if (!(!nova_lane->depth && nova_lane->data && !nova_lane->top && "
                f"{p.extent} <= nova_lane->capacity)) return {symbol}({call});"
            )
            hot.extend(f.lines[right:start])
            hot.extend(declarations)
            hot.extend(fast)
            hot.extend(f.lines[stop:close])
            hot.extend(f.lines[end:])

        fused = fuse(ir, f, on_fast=capture)
        if not hot:
            self.decisions[name] = dict(applied=False, keep="frame spans")
            return fused
        args = ", ".join(ctype(t) + " v_" + x for x, t in params.items()) or "void"
        self.slow[name] = (
            "#if defined(__GNUC__) || defined(__clang__)\n"
            "__attribute__((noinline))\n#endif\n"
            f"static {ctype(ret)} {symbol}({args}) {{\n" + "\n".join(f.lines) + "\n}\n"
        )
        f.lines = hot
        self.decisions[name] = dict(applied=True, site=p.buffer.site, fallback="stream")
        return fused

    def finish_function(self, k, params, ret, body, f):
        # Both dependency traversal and B4 schedule replay finish here.
        super().finish_function(k, params, ret, body, f)
        self.trace[k]["split"] = self.decisions.get(
            k, dict(applied=False, keep="deferred")
        )
        if k in self.slow:
            self.done[k] = self.slow[k] + self.done[k]
