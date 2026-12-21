"""An invariant remainder by the borrowed array length in a dominated body."""

from functools import partial

from ir01 import optimize
from versus_c.llvm01.borrow import Borrowed, length, validate
from versus_c.llvm01.loops import binary, body_rows
from versus_c.llvm01.scalar import module


def remainder(x, d, width=64):
    """Integer model, including intermediate bounds for LLVM flags."""
    base = 1 << width
    assert 0 < d < base and 0 <= x < base
    factor = (base - 1) // d
    product = x * factor
    q = product >> width
    r = x - q * d
    assert product < base**2 and 0 <= r <= x and r < 2 * d
    return r - d if r >= d else r


def plan(ir, loop):
    if loop.op != "while" or loop.scope != 0:
        return
    (test,) = ir.inputs(loop)
    if not binary(test, "<") or any(v.op == "call" for v in ir.ops):
        return
    lhs, n = ir.inputs(test)
    if lhs.type != "usize" or not length(ir, n):
        return
    rows = list(body_rows(ir, loop.regions[0]))
    if any(v.op in ("loop", "while") for v in rows):
        return
    scopes = {v.scope for v in rows}
    # All accepted .len values are from the same immutable parameter.
    hits = {
        v.id
        for v in ir.ops
        if v.scope in scopes and binary(v, "%") and length(ir, ir.inputs(v)[1])
    }
    if hits:
        return n, hits


class Prepared(Borrowed):
    hits = frozenset()

    def loop(self, v):
        setup = plan(self.ir, v)
        if not setup:
            return super().loop(v)
        self.prepared_loop(v, *setup)

    def prepared_loop(self, v, n, hits):
        self.hits = hits
        self.d = self.expr(n)
        empty = self.temp(f"icmp eq i64 {self.d}, 0")
        safe = self.temp(f"select i1 {empty}, i64 1, i64 {self.d}")
        factor = self.temp(f"udiv i64 -1, {safe}")
        self.wide = self.temp(f"zext i64 {factor} to i128")
        super().loop(v)
        self.hits = frozenset()

    def binary(self, v):
        if v.id not in self.hits:
            return super().binary(v)
        # Reaching the body establishes d>0. q is exact or one too small.
        x = self.expr(self.ir.inputs(v)[0])
        wide = self.temp(f"zext i64 {x} to i128")
        prod = self.temp(f"mul nuw i128 {wide}, {self.wide}")
        high = self.temp(f"lshr i128 {prod}, 64")
        q = self.temp(f"trunc i128 {high} to i64")
        used = self.temp(f"mul nuw i64 {q}, {self.d}")
        r = self.temp(f"sub nuw i64 {x}, {used}")
        enough = self.temp(f"icmp uge i64 {r}, {self.d}")
        fix = self.temp(f"select i1 {enough}, i64 {self.d}, i64 0")
        return self.temp(f"sub nuw i64 {r}, {fix}")


def lower(text, *, library=True, multiple=False):
    graphs = optimize(text, compact=True, library=library)[1]
    choice = "multiple" if multiple else "llvm"
    return module(
        graphs, library, emitter=partial(Prepared, choice=choice), validate=validate
    )
