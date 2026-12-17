"""Forward a private array element from a total map to its only fold."""

from itertools import pairwise

from ranges01 import Unknown, need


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
    return src, tmp, producer, consumer, value, reads[0]


def fuse(ir, f):
    def span(v):
        return f.statement_lines[ir.sites[v.id]]

    for region in ir.regions:
        # Scalar literal declarations can move before either loop.
        rows = (ir.ops[k] for k in region if not literal_var(ir, ir.ops[k]))
        for first, second in pairwise(rows):
            if first.op != "while" or second.op != "while":
                continue
            try:
                src, tmp, producer, consumer, value, read = recognize(ir, first, second)
            except Unknown:
                continue
            start, end = span(first)
            other, stop = span(second)
            _, p, key = f.values[ir.sites[value.id]]
            a, b, out = f.values[ir.sites[read.id]]
            lines = f.lines
            # Keep each loop's own locals and both final counter values.
            fast = (
                lines[start : span(producer[0])[0]]
                + ["size_t forwarded; {"]
                + lines[span(producer[0])[0] : p]
                + [f"forwarded={key}; }}"]
                + lines[span(consumer[0])[0] : a]
                + [f"size_t {out}=forwarded;"]
                + lines[b : span(consumer[-1])[1]]
                + lines[span(producer[-1])[0] : end]
            )
            # A capacity trap must still precede any failure in the fold.
            frame = f"v_{tmp.tag}.frame"
            guard = (
                f"if (v_{src.tag}->len <= {frame}.stack->capacity - {frame}.mark) {{"
            )
            lines[start:stop] = (
                lines[end:other]
                + [guard]
                + fast
                + ["} else {"]
                + lines[start:end]
                + lines[other:stop]
                + ["}"]
            )
            return True
    return False
