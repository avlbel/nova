"""Model all suffix cuts and prove the interval update independently of C."""

import argparse
from itertools import product

from digit_proof import accumulate, remainder


def check(values, r, mutants):
    full = sum(values)
    digit = full % r
    expect = accumulate(values, r)
    lower = bad = delta = 0
    upper = r
    for i in range(len(values), -1, -1):
        previous = accumulate(values[:i], r)[1]

        def resolve(bound, inherit):
            negative = (
                digit >= upper and digit > bound or (digit > bound and inherit < 0)
            )
            lo = digit - r if negative else digit
            return (full - lo) // r, lo

        assert resolve(lower, previous) == expect, (values, r, i)
        if lower + 1 == upper or not i:
            assert resolve(lower, 0) == expect
        if "unclamped" not in mutants and resolve(bad, previous) != expect:
            mutants["unclamped"] = (r, values, i)
        if "no_prefix" not in mutants and resolve(lower, 0) != expect:
            mutants["no_prefix"] = (r, values, i)
        if i:
            delta += remainder(values[i - 1], r)
            bad = max(bad, delta)
            lower = max(lower, min(delta, upper - 1))
            upper = max(lower + 1, min(upper, delta + r))
    return len(values) + 1


def lemma():
    from z3 import And, If, Ints, Not, Solver, sat, unsat

    base, a, b, r, c = Ints("base a b r c")
    lo = If(c < b, c, b - 1)
    left = If(a > lo, a, lo)
    hi = If(b < c + base, b, c + base)
    right = If(hi > left, hi, left + 1)
    start = And(base >= 2, 0 <= a, a < b, b <= base, 0 < r, r < base)
    opened = And(a < r, r < b)
    cases = (
        (True, And(a <= left, left < right, right <= b)),
        (r <= a, r <= left),
        (r >= b, r >= right),
        (And(opened, r <= c), r <= left),
        (And(opened, r >= c + base), r >= right),
        (And(opened, c < r, r < c + base), And(left < r, r < right)),
        (b == a + 1, And(left == a, right == b)),
    )
    for before, after in cases:
        solver = Solver()
        solver.add(start, before)
        assert solver.check() == sat
        solver.add(Not(after))
        assert solver.check() == unsat
    print("Z3: 7 reachable cases, no counterexample")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--z3", action="store_true")
    args = p.parse_args()
    if args.z3:
        lemma()
    mutants = {}
    count = 0
    for r, length in ((2, 8), (4, 6), (8, 5)):
        for n in range(length + 1):
            for values in product(range(1 - r, r), repeat=n):
                count += check(values, r, mutants)
    assert len(mutants) == 2
    print(count, "cuts", mutants)
