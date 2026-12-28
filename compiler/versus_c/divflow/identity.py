"""Unsigned quotient/remainder from one multiply-add and a shift.

Let M=2**w, s=2**l <= d < 2*s, N=M*s=a*d+e, 1<=e<=d.
In both branches d*(x*f+b) = x*N+u with 0<=u<N:
* e<=s gives u=N-(x+1)*e (since x+1<=M);
* e> s gives u=x*(d-e) (since 0<=d-e<s).
Writing x=q*d+t gives (x*f+b)/N=q+(t+u/N)/d, in [q,q+1).
The two shifts are division by N rounded down. The subtraction x-q*d
does not underflow and q*d fits a word. The formula requires d>0.

a<M. Rounding up only occurs when d>s, so M*d-N >= M > d-e
and a+1<M too. Thus x*f+b <= (M-1)*M fits two words. Do not
replace the wide multiply-add by incrementing x in a single word.
"""

from argparse import ArgumentParser
from collections import Counter
from random import Random


MAX = 2**64 - 1
SEED = 650281


def prepare(d, w=64):
    """Return factor, bias and post-shift. Reject zero before computing them."""
    if d == 0:
        raise ZeroDivisionError("unsigned divisor")
    assert w > 0 and 0 < d < 1 << w
    shift = d.bit_length() - 1
    s = 1 << shift
    a, r = divmod((s << w) - 1, d)
    if r + 1 <= s:
        return a, a, shift
    return a + 1, 0, shift


def apply(x, d, params, w=64):
    """The operands of the multiply-add are zero-extended before use."""
    f, b, shift = params
    high = (x*f + b) >> w
    q = high >> shift
    return q, x - q*d


def around(d):
    """Endpoints of quotient intervals and carry boundaries, in range only."""
    pivots = (0, d, 2*d, (MAX//2//d)*d, (MAX//d)*d, MAX,
              1 << 31, 1 << 32, 1 << 63)
    return tuple(sorted({p+j for p in pivots for j in (-1, 0, 1) if 0 <= p+j <= MAX}))


def vectors64(smoke=False):
    """Yield (group name, divisor, tuple of numerators) for a foreign harness."""
    if smoke:
        small = (1, 2, 3, 5, 7, 9, 11, 127, 128, 129, 130, 65519, 65520)
    else:
        small = range(1, 65521)
    for d in small:
        yield "small", d, around(d)
    edges = {(1 << i) + j for i in range(16, 65) for j in (-2, -1, 0, 1, 2)}
    for d in sorted(edges):
        if 65520 < d <= MAX:
            yield "edges", d, around(d)
    rng = Random(SEED)
    for _ in range(256 if smoke else 65536):
        d = rng.randrange(1, MAX+1)
        yield "random", d, (rng.getrandbits(64),)
        d = rng.randrange(1, MAX+1)
        multiple = rng.randrange(1, MAX//d+1) * d
        yield "multiple", d, tuple(x for x in (multiple-1, multiple, multiple+1) if x <= MAX)


def check_group(w, d, xs):
    params = prepare(d, w)
    f, b, shift = params
    m = 1 << w
    s = 1 << shift
    assert 0 < f < m and b in (0, f) and s <= d < 2*s
    assert (m-1)*f+b < m*m
    if s == d:
        assert (f, b) == (m-1, m-1)
    if d == m-1:
        assert (f, b) == (s, s)
    for x in xs:
        result = apply(x, d, params, w)
        assert 0 <= x < m and result == divmod(x, d), (w, d, x, params, result)
    return "bias" if b else "up"


def negatives():
    for w in (1, 8, 64):
        try:
            prepare(0, w)
        except ZeroDivisionError:
            pass
        else:
            raise AssertionError("zero divisor accepted")
    # Keep one failing 64-bit example for each plausible implementation error.
    failed = {}
    for d in range(1, 256):
        f, b, l = prepare(d)
        s = 1 << l
        a = ((s << 64)-1)//d
        for x in around(d):
            wrong = {
                "omit bias": x*f >> (64+l),
                "wrap increment": (((x+1) & MAX)*f if b else x*f) >> (64+l),
                "always down": (x*a+a) >> (64+l),
                "always up": (x*(a+1)) >> (64+l),
            }
            for name, q in wrong.items():
                if q != x//d:
                    failed.setdefault(name, (d, x))
    assert len(failed) == 4, failed
    return failed


def audit(smoke=False):
    small, large, branches = Counter(), Counter(), Counter()
    for w in range(1, 8 if smoke else 12):
        xs = range(1 << w)
        for d in range(1, 1 << w):
            small[check_group(w, d, xs)] += len(xs)
    for group, d, xs in vectors64(smoke):
        branches[check_group(64, d, xs)] += len(xs)
        large[group] += len(xs)
    assert set(small) == set(branches) == {"bias", "up"}
    print("exhaustive", sum(small.values()), dict(small))
    print("width 64", sum(large.values()), dict(large), dict(branches))
    print("negative controls (d,x)", negatives())


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    audit(args.smoke)
