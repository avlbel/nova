"""Forward the first checked load in the fused path only."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from intervals01 import scalar
from versus_c.pipeline.aliasing import BOTH, Binding
from versus_c.pipeline.join import Joined, JoinFunction
from versus_c.pipeline.measure import (
    Case,
    Study,
    HERE,
    TASKS,
    Kernel,
    source,
    manual,
    verify,
    samples,
)
from versus_c.pipeline.proofs import typed


class Reads(JoinFunction):
    def __init__(self, *args):
        self.loads = {}
        super().__init__(*args)

    def eval(self, x, want=None):
        start = len(self.lines)
        v = super().eval(x, want)
        if x.op == "field" and x.args[0].op == "index" and scalar(v.t) == "usize":
            self.loads[id(x)] = start, len(self.lines), v.c
        return v


def projection_arg(row):
    return row.args[1].args[1][0]


class Reuse(Joined):
    function = Reads

    def second_view(self, f, first, second, block):
        # recognize() has already established equal arrays and induction
        # variables, no interfering stores and total scalar projections.
        a, b = projection_arg(first), projection_arg(second)
        if a.args[1] != b.args[1] or not all(id(x) in f.loads for x in (a, b)):
            return block(second)
        before, end = f.statement_lines[id(second)]
        start, stop, dst = f.loads[id(b)]
        if not (before <= start < stop <= end):
            return block(second)
        src = f.loads[id(a)][2]
        return f.lines[before:start] + [f"size_t {dst} = {src};"] + f.lines[stop:end]


class Cached(Kernel):
    def generate(self):
        return Reuse(self.text).build(True) + BOTH


def suite():
    cases = {}
    for task in TASKS:
        apps = {
            "c": Kernel(manual(task), "c"),
            "base": Binding(source(task), "base"),
            "both": Binding(typed(task), "both"),
            "proof_r": Binding(typed(task), "proof_r"),
            "reuse": Cached(typed(task), "reuse"),
        }
        pairs = (
            ("c", "c"),
            ("c", "both"),
            ("c", "reuse"),
            ("base", "reuse"),
            ("proof_r", "reuse"),
            ("both", "reuse"),
        )
        cases[task] = Case(apps, samples(task, 201215, 4096), pairs, partial(verify, task))
    return Study(cases, 201215, 40)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--verdict" in sys.argv:
        from versus_c.pipeline.verdict import report

        report(suite(), HERE / "reuse", "both", "reuse", 0.70, controls=("clock", "clang"))
    elif "--validate" in sys.argv:
        from nova01 import Compiler
        from versus_c.pipeline.joined import different_lengths
        from versus_c.pipeline.validate import cli

        sys.argv.remove("--validate")
        cli({"base": Compiler, "reuse": Reuse}, typed, cases=different_lengths)
    else:
        suite().cli(HERE / "reuse")
