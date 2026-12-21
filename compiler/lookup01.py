"""Recognize checked table sums and emit shared loop forwarding plans."""

from dataclasses import dataclass
from itertools import pairwise

from ranges01 import Unknown, need


@dataclass
class Pipeline:
    extent: str
    buffer: object
    producer: list
    consumer: list
    value: object
    reads: list
    action: object
    filtered: bool = False
    reset: object = None
    guards: tuple = ()


def literal_var(ir, v):
    return v.op == "var" and v.type == "usize" and ir.ops[v.inputs[0]].op == "literal"


def counted(ir, loop):
    """Use the same comparison witness as the overflow proof for the step."""
    (test,) = ir.inputs(loop)
    need(test.less_than_len)
    counter, bound = test.less_than_len
    start = ir.ops[counter]
    need(literal_var(ir, start) and start.scope == loop.scope)
    need(int(ir.ops[start.inputs[0]].tag) == 0)
    # First reference is in the test. No initialization via an alias.
    need(ir.uses[counter][0] in test.inputs)
    body = [ir.ops[k] for k in ir.regions[loop.regions[0]]]
    need(len(body) >= 2 and body[-1].op == "assign" and body[-1].root == start.id)
    step, dst = ir.inputs(body[-1])
    need(dst.op == "id" and step.tag == "+" and step.guard == test.id)
    need(any(x.op == "literal" and int(x.tag) == 1 for x in ir.inputs(step)))
    return counter, ir.ops[bound], body


def scalar(ir, v, allowed):
    """Only independent, terminating scalar computations may cross the fold."""
    need(v.type in ("usize", "Array<usize>"))
    need(not (v.risks or v.writes or v.may_diverge))
    if v.op == "id":
        binding = ir.ops[v.root]
        need(
            v.root in allowed
            or (binding.op == "param" and binding.type in ("usize", "&Array<usize>"))
        )
    if v.op == "call":
        need(v.total_call)
    for arg in ir.inputs(v):
        scalar(ir, arg, allowed)


def recognize(ir, first, second):
    i, src, producer = counted(ir, first)
    j, tmp, consumer = counted(ir, second)
    need(src.op == "param" and src.type == "&Array<usize>")
    need(tmp.op == "var" and tmp.scope == first.scope and tmp.type == "Array<usize>")
    need(ir.ops[tmp.inputs[0]].op == "init")
    local = {i}
    for binding in producer[:-2]:
        need(binding.op == "let" and binding.type == "usize")
        scalar(ir, ir.ops[binding.inputs[0]], local)
        local.add(binding.id)
    need(producer[-2].op == "do")
    (push,) = ir.inputs(producer[-2])
    need(push.op == "method" and push.tag == "push" and push.root == tmp.id)
    value = ir.ops[push.inputs[1]]
    scalar(ir, value, local)
    need(len(consumer) == 2 and consumer[0].op == "assign")
    seed = ir.ops[consumer[0].root]
    need(seed.op == "var" and seed.type == "usize" and seed.id not in (i, j))
    fold, dst = ir.inputs(consumer[0])
    need(dst.op == "id" and fold.op == "binary" and fold.tag == "+")
    for arg in ir.inputs(fold):
        scalar(ir, arg, {seed.id, j, tmp.id})
    # Exactly push, len and a single indexed read. No aliases or later uses.
    need(len(ir.uses[tmp.id]) == 3)
    reads = [v for v in ir.ops if v.op == "index" and v.root == tmp.id]
    need(len(reads) == 1 and reads[0].guard == second.inputs[0])
    return Pipeline(
        f"v_{src.tag}->len", tmp, producer, consumer, value, reads, producer[-2]
    )


def select(ir):

    for region in ir.regions:
        # Scalar literal declarations can move before either loop.
        rows = (ir.ops[k] for k in region if not literal_var(ir, ir.ops[k]))
        for first, second in pairwise(rows):
            if first.op != "while" or second.op != "while":
                continue
            try:
                return first, second, recognize(ir, first, second)
            except Unknown:
                continue
    return None


def fuse(ir, f, *, on_fast=None):
    def span(v):
        return f.statement_lines[ir.sites[v.id]]

    selected = ir.pipeline if ir.flow is not None else select(ir)
    if not selected:
        return False

    first, second, p = selected
    lines = f.lines
    start, end = span(first)
    other, stop = span(second)
    _, cut, key = f.values[ir.sites[p.value.id]]
    typ = f.ct(p.value.type)
    signal = "bool sent=false; " if p.filtered else ""
    send = "sent=true;" if p.filtered else ""
    receive = "if(sent)" if p.filtered else ""
    begin = span(p.producer[0])[0]
    step = span(p.producer[-1])[0]
    # Keep producer locals out of the consumer's lexical scope.
    fast = lines[start:begin] + [f"{typ} forwarded;", signal + "{"] + lines[begin:cut]
    fast += (
        [f"forwarded={key};{send}"]
        + lines[span(p.action)[1] : step]
        + ["} " + receive + "{"]
    )
    cursor = span(p.consumer[0])[0]
    for read in p.reads:
        a, b, out = f.values[ir.sites[read.id]]
        fast += lines[cursor:a] + [f"{typ} {out}=forwarded;"]
        cursor = b
    # A reset means both loops use the same induction variable.
    last = span(p.consumer[-1])[0 if p.reset else 1]
    fast += lines[cursor:last] + ["}"] + lines[step:end]
    frame = f"v_{p.buffer.tag}.frame"
    guard = f"{p.extent} <= {frame}.stack->capacity - {frame}.mark"
    if p.guards:
        guard += f" && ({p.extent}==0 || (" + " && ".join(p.guards) + "))"
    declarations = lines[end:other]
    reset = []
    if p.reset:
        a, b = span(p.reset)
        declarations = lines[end:a] + lines[b:other]
        reset = lines[a:b]
    if on_fast is not None:
        # Offer the proven arm before replacing the two statement spans.
        on_fast(start, stop, declarations, fast)
    lines[start:stop] = (
        declarations
        + [f"if ({guard}) {{"]
        + fast
        + ["} else {"]
        + lines[start:end]
        + reset
        + lines[other:stop]
        + ["}"]
    )
    return True
