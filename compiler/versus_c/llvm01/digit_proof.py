"""One-step integer lemma and differential tests for the D127 suffix search."""

import argparse
from itertools import product


def quotient(x, base):
    return x // base if x >= 0 else -((-x) // base)


def remainder(x, base):
    return x - base * quotient(x, base)


def accumulate(values, base):
    hi = lo = 0
    for v in values:
        hi += quotient(v, base)
        lo += remainder(v, base)
        hi += quotient(lo, base)
        lo = remainder(lo, base)
    return hi, lo


def recover(values, base, mutation=None):
    total = sum(values)
    digit = total % base
    cursor = digit
    for x in reversed(values):
        if not cursor:
            break
        t = cursor - remainder(x, base)
        if t > base if mutation == "strict" else t >= base:
            digit -= base
            break
        if t <= 0:
            break
        if mutation != "stale":
            cursor = t
    return (total - digit) // base, digit


def verify():
    bad = {}
    count = 0
    for base, length in ((2, 8), (4, 6), (8, 5)):
        for n in range(length + 1):
            for values in product(range(1 - base, base), repeat=n):
                expected = accumulate(values, base)
                assert recover(values, base) == expected
                assert expected[0] * base + expected[1] == sum(values)
                for mutant in ("stale", "strict"):
                    if mutant not in bad and recover(values, base, mutant) != expected:
                        bad[mutant] = (base, values, expected)
                count += 1
    assert len(bad) == 2
    print(count, "short sequences", bad)


def lemma():
    from z3 import And, If, Ints, Not, Or, Solver, sat, unsat

    base, lo, d = Ints("base lo d")
    temp = lo + d
    # |temp| < 2*base. One signed carry/borrow suffices.
    out = If(temp >= base, temp - base, If(temp <= -base, temp + base, temp))
    r = If(out < 0, out + base, out)
    t = r - d
    bounds = And(base >= 2, lo > -base, lo < base, d > -base, d < base)
    cases = (
        (r == 0, out == 0),
        (And(r > 0, t <= 0), out == r),
        (And(r > 0, t >= base), out == r - base),
        (
            And(r > 0, t > 0, t < base),
            Or(And(lo == t, out == r), And(lo == t - base, out == r - base)),
        ),
    )
    for condition, conclusion in cases:
        solver = Solver()
        solver.add(bounds, condition)
        assert solver.check() == sat
        solver.add(Not(conclusion))
        assert solver.check() == unsat
    print("Z3: 4 reachable cases, no counterexample")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--z3", action="store_true")
    args = p.parse_args()
    if args.z3:
        lemma()
    verify()
