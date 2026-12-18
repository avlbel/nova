"""P2.3 controls and a diagnostic replay with candidate choice held constant."""
import copy
from collections import Counter

import flow01
import lookup01
from propagate01 import Output
from versus_c.ir_fusion.cases import SOURCE, change


def competition(first=True, filtered=True):
    bits = """var bits = Array<usize>()
        var k: usize = 0
        while k < events.len {
            if events[k] % 2 != 0 { bits.push(events[k] % 2) }
            k = k + 1
        }
        var odds: usize = 0
        var p: usize = 0
        while p < bits.len {
            odds = odds + bits[p]
            p = p + 1
        }
        """
    if not filtered:
        bits = change(bits, "if events[k] % 2 != 0 { bits.push(events[k] % 2) }",
                      "bits.push(events[k] % 2)")
    anchor = "var ids" if first else "return sum"
    return change(change(SOURCE, anchor, bits + anchor), "return sum", "return sum + odds")


def mutations():
    yield "repeat", change(SOURCE, "sum + weights[ids[j]]", "sum + ids[j] + ids[j]")
    yield "reverse", change(SOURCE, "ids[j]", "ids[ids.len-1-j]")
    yield "recurrence", change(change(SOURCE, "var ids", "var bias: usize = 0\n        var ids"),
                               "encode(events[i])", "bias").replace("sum = sum +", "bias = bias +")
    yield "conditional_end", change(SOURCE, "j < ids.len", "j < ids.len && j < 12")
    yield "consumer_break", change(SOURCE, "sum = sum +", "if j > 1 { break }\n            sum = sum +")


def between(ir, a, b):
    block = flow01.rows(ir, a.scope)
    return block[block.index(a)+1:block.index(b)]


def replay(src, compiler, graphs):
    """Reuse the narrow choice, recompute its plan with flow, then emit fresh C."""
    out = Output(src, compact=False)
    out.program, out.fns = compiler.program, compiler.fns
    out.records, out.entities = compiler.records, compiler.entities
    out.narrow, out.trace, out.plans = Counter(), {}, compiler.plans
    out.eliminate, out.lookup = True, {}
    for name, ir in graphs.items():
        view = copy.copy(ir)
        out.lookup[name] = view
        view.flow, view.pipeline = [], None
        choice = lookup01.select(ir)
        if choice:
            a, b, old = choice
            new = flow01.analyze(ir, a, b, between(ir, a, b))
            assert old == new
            view.pipeline = a, b, new
    return out.build(True)
