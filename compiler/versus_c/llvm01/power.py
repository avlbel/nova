"""Independent loop versioning and exact remainder-index proof controls."""

from functools import partial

from ir01 import optimize
from versus_c.llvm01.borrow import Borrowed, validate
from versus_c.llvm01.divisor import Prepared, remainder
from versus_c.llvm01.scalar import module

MODES = ("llvm", "proof", "split", "both")


def model(x, d, width=64):
    assert 0 < d < 1 << width and 0 <= x < 1 << width
    mask = d - 1
    if d & mask == 0:
        return x & mask
    return remainder(x, d, width)


class Power(Prepared):
    def __init__(self, *args, mode, choice):
        super().__init__(*args, choice=choice)
        self.split = mode in ("split", "both")
        self.proof = mode in ("proof", "both")
        self.mask = None

    def prepared_loop(self, v, n, hits):
        if not self.split:
            return super().prepared_loop(v, n, hits)
        d = self.expr(n)
        # Internal modular subtraction, even at d=0. Only nonzero d
        # can enter the specialized path. Never speculate a user operation.
        mask = self.temp(f"sub i64 {d}, 1")
        rest = self.temp(f"and i64 {d}, {mask}")
        one = self.temp(f"icmp eq i64 {rest}, 0")
        nonzero = self.temp(f"icmp ne i64 {d}, 0")
        use_mask = self.temp(f"and i1 {nonzero}, {one}")
        special, general, done = self.fresh(), self.fresh(), self.fresh()
        self.branch(use_mask, special, general)
        self.start(special)
        self.mask, self.hits = mask, hits
        Borrowed.loop(self, v)
        self.mask, self.hits = None, frozenset()
        self.jump(done)
        self.start(general)
        super().prepared_loop(v, n, hits)
        self.jump(done)
        self.start(done)

    def binary(self, v):
        if self.mask is not None and v.id in self.hits:
            x = self.expr(self.ir.inputs(v)[0])
            return self.temp(f"and i64 {x}, {self.mask}")
        return super().binary(v)

    def guard_index(self, v, index, at, ref):
        # The single immutable array in this subset supplies both the
        # divisor and the bound. The complete index has already executed.
        if self.proof and index.id in self.hits:
            return
        super().guard_index(v, index, at, ref)


def lower(text, mode, *, library=True, multiple=False):
    if mode not in MODES:
        raise ValueError(mode)
    graphs = optimize(text, compact=True, library=library)[1]
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs,
        library,
        emitter=partial(Power, mode=mode, choice=choice),
        validate=validate,
    )
