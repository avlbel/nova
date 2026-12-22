"""Generate variants of D120, plus independent all-field and first-error oracles."""

from itertools import pairwise
from operator import eq, gt, lt, ne
from pathlib import Path
from random import Random

from digit_proof import quotient, remainder

LOW, HIGH = -(1 << 31), (1 << 31) - 1
DIRECT = (Path(__file__).parent / "direct.nova").read_text()
OPS = {"==": eq, "!=": ne, "<": lt, ">": gt}
LABELS = ("time", "value", "other")
FIELDS = ("id", "stock")
NORMAL = (1048576, 1048576)
DEFAULT = (0, ">", 0)


def program(radices=NORMAL, test=DEFAULT, coords=(0, 1, 1)):
    left, op, right = test
    prefix = DIRECT.split("    time_high:")[0]
    fn = DIRECT[DIRECT.index("}\n\nfn work") : DIRECT.index("    var th:")]
    loop = DIRECT[DIRECT.index("    while") : DIRECT.index("        if row.")]
    loop += f"        if row.{FIELDS[left]} {op} items[i + 1].{FIELDS[right]} {{\n            count = count + 1\n"
    end = DIRECT[
        DIRECT.index("        }\n        i =") : DIRECT.index("        time_high: th")
    ]
    for j, r in enumerate(radices):
        label = LABELS[j]
        v = label[0]
        field = FIELDS[coords[j]]
        prefix += f"    {label}_high: i32\n    {label}_low: i32\n"
        fn += f"    var {v}h: i32 = 0\n    var {v}l: i32 = 0\n"
        loop += f"""            {v}h = {v}h + row.{field} / {r}
            {v}l = {v}l + row.{field} % {r}
            {v}h = {v}h + {v}l / {r}
            {v}l = {v}l % {r}
"""
        end += f"        {label}_high: {v}h,\n        {label}_low: {v}l,\n"
    return prefix + fn + loop + end[:-2] + "\n    }\n}\n"


def evaluate(rows, radices, test=DEFAULT, coords=(0, 1, 1)):
    count = 0
    hi = [0] * len(radices)
    lo = [0] * len(radices)
    start = 21 + 4 * len(radices) - 4
    left, op, right = test
    for a, b in pairwise(rows):
        if not OPS[op](a[left], b[right]):
            continue
        count += 1
        for j, r in enumerate(radices):
            x = a[coords[j]]
            hi[j] += quotient(x, r)
            if not LOW <= hi[j] <= HIGH:
                return f"{start + 4 * j}:18"
            lo[j] += remainder(x, r)
            assert LOW <= lo[j] <= HIGH
            hi[j] += quotient(lo[j], r)
            if not LOW <= hi[j] <= HIGH:
                return f"{start + 4 * j + 2}:18"
            lo[j] = remainder(lo[j], r)
    return (count, *(y for pair in zip(hi, lo) for y in pair))


def cases():
    yield NORMAL, DEFAULT, (0, 1)
    yield (2,), DEFAULT, (0,)
    yield (4, 8), (0, "!=", 0), (1, 0)
    yield (8, 8), DEFAULT, (0, 1)
    yield (16, 32, 8), (1, "<", 0), (0, 1, 0)
    yield (64, 128), (1, "==", 1), (0, 1)
    yield (1024, 256), (0, ">", 1), (1, 0)
    yield (2**30, 2**29), DEFAULT, (0, 1)


def samples(minimum):
    rng = Random(127)
    edge = [LOW, HIGH, 0, 1, -1, minimum - 1, 1 - minimum, minimum, -minimum]
    yield []
    yield [(LOW, HIGH)]
    yield [(3, 7), (2, 2), (1, -3), (0, 1)]
    yield [(3, -7), (2, -2), (1, 3), (0, 1)]
    for n in sorted(
        {2, 3, 7, 8, 9, 16, 31, 257, 4096}
        | ({minimum + j for j in (-1, 0, 1, 2, 3)} if minimum <= 1024 else set())
    ):
        yield [(HIGH - i, LOW) for i in range(n)]
        yield [(HIGH - i, HIGH) for i in range(n)]
        yield [(i, HIGH - i) for i in range(n)]
        yield [(LOW if i % 2 else HIGH, LOW) for i in range(n)]
        for _ in range(6):
            yield [(rng.choice(edge), rng.choice(edge)) for i in range(n)]
            yield [(rng.randint(LOW, HIGH), rng.randint(LOW, HIGH)) for i in range(n)]
