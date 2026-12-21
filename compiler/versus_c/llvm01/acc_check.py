from random import Random
from probe import probe
from versus_c.llvm01.accumulate import lower
from versus_c.llvm01.loops import TOP

TERMS = {
    "near": "a[i] % 256",
    "early": "(a[i] + 1) % 256",
    "index": "a[i + 1] % 256",
    "even": "a[i] % 256",
    "count": "1",
}
MODULE = "".join(
    f"""fn {name}(a:&Array<usize>)->usize{{
    var i:usize=0
    var s:usize={TOP - 510 if name != "count" else TOP - 2}
    while i < a.len {{
        if {"a[i] % 11 == 0" if name in ("count", "even") else "true"} {{
            s = s + {term}
        }}
        i=i+1
    }}
    return s
}}
"""
    for name, term in TERMS.items()
)


def model(name, xs):
    line = list(TERMS).index(name) * 11 + 6
    total = TOP - (2 if name == "count" else 510)
    for i, x in enumerate(xs):
        if name in ("count", "even") and divmod(x, 11)[1]:
            continue
        if name == "early" and x == TOP:
            return f"{line}:22", "overflow"
        if name == "index" and i + 1 == len(xs):
            return f"{line}:21", "index out of range"
        word = xs[i + 1] if name == "index" else x + int(name == "early")
        total += 1 if name == "count" else word & 255
        if total > TOP:
            return f"{line}:17", "overflow"
    return total


def samples():
    rng = Random(201305)
    for name in TERMS:
        for xs in (
            [],
            [TOP],
            [255, 255],
            [0, 1, 1],
            [255, 255, 1],
            [0, 0, 0],
            [254, 254, TOP],
            [254, 254, 1, TOP],
            [0, 255, 255, 1],
            [0, 255, 255],
            [253, 253, 253],
            [11] * 512,
        ):
            yield name, xs, model(name, xs)
        for _ in range(512):
            xs = [rng.getrandbits(64) for _ in range(rng.randrange(1, 4))]
            yield name, xs, model(name, xs)
        for _ in range(128):
            xs = [rng.randrange(8) for _ in range(rng.randrange(1, 99))]
            yield name, xs, model(name, xs)


if __name__ == "__main__":
    probe(MODULE, list(TERMS), samples, lower)
