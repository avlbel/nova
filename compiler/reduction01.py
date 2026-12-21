"""Conditional sum checks and optional bulk growth of a private usize array.

Consume a single validated flow01 pair. No change to the selected storage
width, the induction proof, or the choice of whether to fuse the loops.
"""

from collections import Counter
from dataclasses import dataclass

from flow01 import tree
from intervals01 import FULL
from lookup01 import literal_var
from compiler01 import ctype


def unique_writes(ir, consumer):
    """Count all writes, including conditional ones and the induction step."""
    writes = Counter()
    for op in tree(ir, consumer):
        if op.op in ("call", "unary"):
            return None
        if "*" in op.writes:
            # flow01 permits direct writes to the caller's output. A caller
            # cannot hold an alias to an unborrowed scalar created here.
            if op.op != "assign":
                return None
            _, dst = ir.inputs(op)
            if dst.op != "index" or dst.root is None:
                return None
            target = ir.ops[dst.root]
            if target.op != "param" or target.type != "&mut Array<usize>":
                return None
        writes.update(op.writes)
    return {root for root, count in writes.items() if count == 1}


def sums(ir, first, second, pair, upper):
    if not 1 < upper < FULL[1]:
        return
    once = unique_writes(ir, second)
    if not once:
        return
    elements = {read.id for read in pair.reads}
    for stmt in pair.consumer:
        if stmt.op != "assign" or stmt.root not in once:
            continue
        add, dest = ir.inputs(stmt)
        if not (
            dest.op == "id"
            and add.op == "binary"
            and add.tag == "+"
            and add.risks == ("overflow",)
        ):
            continue
        acc = ir.ops[dest.root]
        if not (
            first.id < acc.id < second.id
            and acc.scope == 0
            and literal_var(ir, acc)
            and int(ir.inputs(acc)[0].tag) == 0
        ):
            continue
        left, right = ir.inputs(add)
        if left.id in elements:
            left, right = right, left
        if left.op == "id" and left.root == acc.id and right.id in elements:
            # Before iteration j: acc <= j * upper. This becomes a proof
            # only if the target's logical capacity times upper fits. Do
            # not clear risks or put this site among unconditional facts.
            add.proof, add.guard = "capacity bound", second.inputs[0]
            yield ir.sites[add.id], (add.site, upper)


@dataclass(frozen=True)
class Reservation:
    loop: int
    owner: str
    extent: str
    site: str
    snapshot: str | None

    def emit(self, f):
        start, stop = f.statement_lines[self.loop]
        pushes = [i for i in f.push_sites if start <= i < stop]
        if len(pushes) != 1:
            return False
        (push,) = pushes
        lines = f.lines
        fast = lines[start:push] + lines[push + 1 : stop]
        if self.snapshot:
            # Only the producer sees the new descriptor. No read of an
            # empty input's data pointer or of uninitialized frame fields.
            name = "v_" + self.snapshot
            typ = ctype("Array<usize>")
            fast = [
                f"{typ} nova_input={{.len={name}->len,.data={name}->len?{name}->data:NULL}};",
                "{",
                f"{typ} *{name}=&nova_input;",
                *fast,
                "}",
            ]
        frame = self.owner + ".frame"
        guard = (
            f"{self.owner}.len==0 && {frame}.level=={frame}.stack->depth && "
            f"{self.extent}<={frame}.stack->capacity-{frame}.mark"
        )
        lines[start:stop] = [
            f"if ({guard}) {{",
            f'resize_frame({frame},{self.extent},"{self.site}");',
            *fast,
            "} else {",
            *lines[start:stop],
            "}",
        ]
        return True


class Reduction:
    def __init__(self, prove_sum, reserve):
        self.prove_sum = prove_sum
        self.bounds = {}
        self.mode = reserve
        self.bulk = None
        self.keep = "compact_store"

    def analyze(self, ir, selected, storage):
        if not selected:
            self.keep = "no eligible pair"
            return
        first, second, pair = selected
        (test,) = ir.inputs(second)
        if (
            first.scope != 0
            or pair.filtered
            or pair.reset
            or test.less_than_len != (pair.consumer[-1].root, pair.buffer.id)
        ):
            self.keep = "incomplete traversal"
            return
        if pair.buffer.type != "Array<usize>" or pair.buffer.id not in (
            storage.array or ()
        ):
            self.keep = "no private usize storage"
            return
        if self.prove_sum:
            self.bounds.update(sums(ir, first, second, pair, storage.elements[1]))
        if not self.mode:
            return
        # The producer may neither observe an early change of stack top
        # nor fail before the corresponding original push.
        if pair.guards or any(x.op in ("call", "unary") for x in tree(ir, first)):
            self.keep = "producer requires checks"
            return
        snapshot = None
        (test,) = ir.inputs(first)
        if self.mode == "view" and test.less_than_len:
            src = ir.ops[test.less_than_len[1]]
            if src.op == "param" and src.type == "&Array<usize>":
                snapshot = src.tag
        self.bulk = Reservation(
            ir.sites[first.id],
            "v_" + pair.buffer.tag,
            pair.extent,
            pair.action.site,
            snapshot,
        )

    def guard(self, site, line):
        _, upper = self.bounds[site]
        # Even Narrow8_usize uses the logical size_t capacity.
        return f"if (NOVA_LIMIT(size_t) > SIZE_MAX / UINT64_C({upper})) " + line

    def finish(self, trace, f):
        if self.prove_sum:
            trace["sum_bounds"] = [
                {"site": site, "upper": u} for site, u in self.bounds.values()
            ]
        if self.mode:
            ok = self.bulk is not None and self.bulk.emit(f)
            info = trace["reserve"] = {"mode": self.mode, "applied": ok}
            if ok:
                info["site"] = self.bulk.site
                if self.bulk.snapshot:
                    info["snapshot"] = self.bulk.snapshot
            else:
                info["keep"] = "push emission" if self.bulk else self.keep
