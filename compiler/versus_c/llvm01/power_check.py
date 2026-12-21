"""Run the four native paths on common guarded pages and exact traps."""

from functools import partial
from random import Random

from probe import probe
import div_check
from versus_c.llvm01 import power
from versus_c.llvm01.loops import TOP


EXTRA = """fn around(a:&Array<usize>)->usize{
    let n=a.len
    var i:usize=0
    var r:usize=0
    if n==0 { return a[0] }
    while i<n {
        r=a[(a[i]+1)%n]
        i=i+1
    }
    return a[r%n]
}
fn outside(a:&Array<usize>)->usize{
    var i:usize=0
    var r:usize=0
    while i<a.len {
        r=a[(a[i]%a.len)+1]
        i=i+1
    }
    return r
}
fn two(a:&Array<usize>)->usize{
    var i:usize=0
    var j:usize=0
    var r:usize=0
    while i<a.len {
        i=i+1
        if i==1 { continue }
        r=a[a[i-1]%a.len]
        if r==0 { break }
    }
    while j<a.len {
        r=a[r%a.len]
        j=j+1
    }
    return r
}
"""
MODULE = div_check.MODULE + EXTRA
NAMES = list(div_check.TERMS) + ["around", "outside", "two"]


def result(name, xs):
    n = len(xs)
    if name == "around":
        if not xs:
            return "82:22", "index out of range"
        if TOP in xs:
            return "84:14", "overflow"
        return xs[xs[(xs[-1] + 1) % n] % n]
    if name == "outside":
        if any(x % n == n - 1 for x in xs):
            return "93:11", "index out of range"
        return xs[xs[-1] % n + 1] if xs else 0
    assert name == "two"
    r = 0
    for x in xs[1:]:
        r = xs[x % n]
        if not r:
            break
    for _ in xs:
        r = xs[r % n]
    return r


def samples():
    yield from div_check.samples()
    rng = Random(201315)
    for name in NAMES[-3:]:
        for xs in (
            [],
            [0],
            [TOP],
            [0, TOP],
            [0, 1, 2],
            [11, 22, 44, 55],
            [1, 0, 2, TOP, 0, 3, 4, 0],
        ):
            yield name, xs, result(name, xs)
        for n in range(1, 513):
            xs = [rng.getrandbits(64) for _ in range(n)]
            if name == "outside" and n > 1:
                xs = [x % (n - 1) for x in xs]
            yield name, xs, result(name, xs)


def math_check():
    count = 0
    for width in range(1, 11):
        for d in range(1, 1 << width):
            for x in range(1 << width):
                assert power.model(x, d, width) == x % d
                count += 1
    edges = {0, TOP} | {2**i + j for i in range(64) for j in (-1, 0, 1)}
    for d in edges - {0}:
        for x in edges:
            assert power.model(x, d) == x % d
            count += 1
    print("model", count)


if __name__ == "__main__":
    math_check()
    probe(
        MODULE, NAMES, samples, {m: partial(power.lower, mode=m) for m in power.MODES}
    )
