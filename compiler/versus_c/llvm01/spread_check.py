"""Preserve the first failure and short-circuit behavior of single-loop counts."""

from probe import probe
from versus_c.llvm01.accumulate import single
from versus_c.llvm01.loops import TOP

PREDICATES = {
    "small": "a[i] < 65536",
    "early": "(a[i]+1)%11==0",
    "left": "a[i+1]+1/i==0",
    "right": "1/i+a[i+1]==0",
    "skip": "i+1<a.len && a[i+1]%11==0",
}
MODULE = "".join(
    f"""fn {name}(a:&Array<usize>)->usize{{
    var i:usize=0
    var s:usize=0
    while i < a.len {{
        if {test} {{ s=s+1 }}
        i=i+1
    }}
    return s
}}
"""
    for name, test in PREDICATES.items()
)


def model(name, xs):
    if not xs:
        return 0
    if name == "small":
        return sum(x < 65536 for x in xs)
    if name == "early":
        return ("14:13", "overflow") if TOP in xs else sum(x % 11 == 10 for x in xs)
    if name == "left":
        return (
            ("23:12", "index out of range")
            if len(xs) == 1
            else ("23:19", "zero divisor")
        )
    if name == "right":
        return "32:12", "zero divisor"
    assert name == "skip"
    return sum(x % 11 == 0 for x in xs[1:])


def samples():
    for name in PREDICATES:
        for xs in (
            [],
            [0],
            [TOP],
            [0, TOP],
            [11, 22, 10, 65535, 65536, TOP - 1],
            list(range(512)),
        ):
            yield name, xs, model(name, xs)


if __name__ == "__main__":
    assert single(MODULE).count("add nuw i64") == len(PREDICATES)
    probe(MODULE, list(PREDICATES), samples, single)
