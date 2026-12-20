"""An isolated call-site experiment. No assumption about the callee's other callers."""

import argparse
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from intervals01 import MAX
from nova01 import Compiler, Error, Function


def mask(interval):
    if interval is None:
        return None
    low, high = interval
    if not 0 <= low < high <= MAX:
        return None
    bits = (1 << high.bit_length()) - 1
    return bits if bits < MAX else None


@dataclass(frozen=True)
class Use:
    owner: str
    target: str
    call: str
    argument: str
    interval: tuple
    mask: int


class ProjectFunction(Function):
    def __init__(self, comp, k, params, ret):
        self.current_call = None
        self.owner_name = k
        super().__init__(comp, k, params, ret)

    def call(self, node):
        previous = self.current_call
        self.current_call = None
        try:
            head, args = node.args
            if head.op == "id" and len(args) == 1:
                name = head.args[0]
                fn = self.comp.fns.get(name)
                if fn and fn[2] == "usize" and list(fn[1].values()) == ["usize"]:
                    self.current_call = (node, name, args[0])
            return super().call(node)
        finally:
            self.current_call = previous

    def value(self, x, want=None, *, checked_by_callee=False):
        v = super().value(x, want, checked_by_callee=checked_by_callee)
        if not (checked_by_callee and self.current_call and want == v.t == "usize"):
            return v
        node, target, arg = self.current_call
        if x is not arg:
            return v
        bounds = self.intervals.get(id(x))
        bits = mask(bounds)
        if bits is None:
            return v
        self.comp.uses.append(Use(self.owner_name, target, node.pos, x.pos, bounds, bits))
        # The operand is evaluated once. Its successful result is unchanged by this mask.
        return replace(v, c=f"((size_t)(({v.c}) & UINT64_C({bits})))")


class ProjectCompiler(Compiler):
    def __init__(self, text):
        super().__init__(text)
        self.uses = []

    def checked_function(self, k, params, ret, body):
        f = ProjectFunction(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return f


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--emit", action="store_true")
    args = p.parse_args()
    try:
        comp = ProjectCompiler(args.source.read_text())
        output = comp.build(True)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    if args.emit:
        print(output, end="")
    else:
        print(json.dumps([asdict(u) for u in comp.uses], indent=2))
