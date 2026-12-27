"""Sharp bounds for the worst of four balanced medians. No edits to the records."""
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, product
from statistics import median

import native


def bounds(a, b, keep):
    assert 0 < keep <= len(a) == len(b)
    a, b = sorted(a), sorted(b)
    return median(a[:keep]+b[:keep]), median(a[-keep:]+b[-keep:])


def validate():
    # Exhaustive reference with repeated values and unequal groups of observations.
    for a, b in (([0, 0, 2, 4], [1, 2, 7, 7]), ([8, 3, 5], [2, 1, 0])):
        for k in range(1, len(a)+1):
            values = [median(x+y) for x, y in product(combinations(a, k), combinations(b, k))]
            assert bounds(a, b, k) == (min(values), max(values))


def analyze():
    cells = defaultdict(lambda: ([], []))
    for folder, seed in zip(native.SERIES, native.SEEDS, strict=True):
        base = native.ROOT / folder
        native.replay(base, seed)
        for row in native.read(base / "timing.csv"):
            name = row["name"]
            if not name.startswith(tuple(m + "_" for m in native.NOVA)):
                continue
            assert int(row["peak_app"]) <= native.MAX_KIB
            groups = cells[name, folder, row["order"]]
            groups[int(row["flip"])].append(Fraction(int(row["ns_app"]), int(row["ns_c"])))
    assert len(cells) == 32
    cuts = Fraction(11, 10), Fraction(5, 4)
    for name in sorted({k[0] for k in cells}):
        rows = [value for key, value in cells.items() if key[0] == name]
        assert len(rows) == 4 and all(len(a) == len(b) == 15 for a, b in rows)
        print(name)
        for k in (15, 14, 10):
            # Cell choices are independent, their worst values can be attained together.
            low, high = map(max, zip(*(bounds(a, b, k) for a, b in rows)))
            print(k*2, f"{float(low):.6f}", f"{float(high):.6f}",
                  *("pass" if high <= cut else "fail" if low > cut else "both" for cut in cuts))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    validate()
    analyze()
