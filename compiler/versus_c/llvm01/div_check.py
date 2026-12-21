from random import Random

from probe import probe
from versus_c.llvm01.divisor import remainder, lower
from versus_c.llvm01.loops import TOP

TERMS = {
    "last": "a[i] % a.len",
    "nested": "a[a[a[i] % a.len] % a.len]",
    "add": "(a[i] + 1) % a.len",
    "left": "(a[i+1] + 1/i) % a.len",
    "right": "(1/i + a[i+1]) % a.len",
    "skip": "a[i+1] % a.len",
    "other": "a[i] % i",
}
MODULE = "".join(
    f"""fn {name}(a:&Array<usize>)->usize{{
    var i:usize=0
    var r:usize=0
    while i < a.len {{
        if {"i+1 < a.len && a[i+1] % 11 == 0" if name == "skip" else "true"} {{
            r = {term}
        }}
        i=i+1
    }}
    return r
}}
"""
    for name, term in TERMS.items()
)


def model(name, xs):
    n = len(xs)
    if not n:
        return 0
    if name == "last":
        return xs[-1] % n
    if name == "nested":
        return xs[xs[xs[-1] % n] % n]
    if name == "add":
        return ("28:18", "overflow") if TOP in xs else (xs[-1] + 1) % n
    if name == "left":
        return ("39:18", "index out of range") if n == 1 else ("39:27", "zero divisor")
    if name == "right":
        return "50:18", "zero divisor"
    if name == "skip":
        return next((x % n for x in reversed(xs[1:]) if x % 11 == 0), 0)
    assert name == "other"
    return "72:17", "zero divisor"


def samples():
    rng = Random(201308)
    for name in TERMS:
        for xs in (
            [],
            [0],
            [TOP],
            [1, 0],
            [TOP, 0, 1],
            [0, TOP],
            [11, 22, 0, 3, 121],
            list(range(512)),
        ):
            yield name, xs, model(name, xs)
        if name in ("left", "right", "other"):
            continue
        for n in range(1, 513):
            xs = [rng.getrandbits(64) for _ in range(n)]
            xs[-1] = (
                (TOP, TOP - 1, n - 1, n, n + 1, xs[-1])[n % 6]
                if name != "add"
                else xs[-1]
            )
            yield name, xs, model(name, xs)


def math_check():
    count = 0

    def check(x, d, w=64):
        nonlocal count
        assert remainder(x, d, w) == x % d
        count += 1

    for w in range(1, 11):
        for d in range(1, 1 << w):
            for x in range(1 << w):
                check(x, d, w)
    edges = {0, TOP} | {2**i + j for i in range(64) for j in (-1, 0, 1)}
    for d in edges - {0}:
        for x in edges | {TOP // d * d, TOP // d * d - 1}:
            check(x, d)
    rng = Random(201309)
    for _ in range(100000):
        check(rng.getrandbits(64), rng.randrange(1, TOP + 1))
    print("model", count)


if __name__ == "__main__":
    math_check()
    probe(MODULE, list(TERMS), samples, lower)
