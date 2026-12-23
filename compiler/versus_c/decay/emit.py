"""An isolated consumer of the proof. Shared C11 and LLVM IR producers."""

from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
COMP = HERE.parents[1]
sys.path.insert(0, str(COMP))
import ir01  # noqa: E402
from llvm_backend01 import external, scalar  # noqa: E402
from proof import shrinking  # noqa: E402


def c11(src):
    baseline, graphs = ir01.optimize(src, compact=True)
    reference = baseline.build(True)
    proofs = {k: shrinking(ir) for k, ir in graphs.items()}
    new = ir01.Output(src, compact=True, _parsed=baseline.program)
    new.narrow, new.trace, new.plans = Counter(), {}, baseline.plans
    new.eliminate, new.lookup = True, {}
    for k, ir in graphs.items():
        new.plans[k].safe.update(ir.sites[i] for i in proofs[k])
    candidate = new.build(True)
    assert baseline.info == new.info
    if not any(proofs.values()):
        assert reference == candidate
    return reference, candidate, proofs


class Decay(external.External):
    def __init__(self, *args):
        super().__init__(*args, choice="llvm")
        self.decay = shrinking(self.ir)

    def binary(self, v):
        if v.id in self.decay:
            a, b = self.ir.inputs(v)
            return self.temp(f"add nuw i64 {self.expr(a)}, {self.expr(b)}")
        return super().binary(v)


def llvm(src):
    graphs = ir01.checked_graphs(src, library=True)
    reference = external.emit(graphs)
    candidate = scalar.module(graphs, True, emitter=Decay)
    proofs = {k: shrinking(ir) for k, ir in graphs.items()}
    if not any(proofs.values()):
        assert reference == candidate
    return reference, candidate, proofs
