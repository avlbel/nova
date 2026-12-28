"""Exploratory balanced deletions. Run short_results.py for full archival validation."""
from collections import defaultdict
from csv import DictReader
from fractions import Fraction
from statistics import median

from short_results import CHANGED, LIMITS, ROOT, starts_at
from short_run import REPS


def bounds(raw):
    a, b = map(sorted, raw)
    assert len(a) == len(b) == 12
    return median(a[:-1]+b[:-1]), median(a+b), median(a[1:]+b[1:])


def run():
    failures = {mode: [set(), set(), set()] for mode in CHANGED}
    for series in ("short1", "short2"):
        cells = defaultdict(lambda: ([], []))
        with (ROOT/series/"timing.csv").open() as f:
            for r in DictReader(f):
                p, t, n, order, a, b = (r[k] for k in ("profile","task","n","order","a","b"))
                if not p.endswith("haswell") or t == "branch" or not int(n):
                    continue
                if b in CHANGED and a != b and a in LIMITS:
                    cells[p,t,int(n),order,a,b][int(r["flip"])].append(
                        Fraction(int(r["ns_b"]), int(r["ns_a"])))
        assert len(cells) == 2*280*7
        for key, raw in sorted(cells.items()):
            _, _, n, _, a, b = key
            limit = Fraction(str(LIMITS[a]))
            values = bounds(raw)
            for x, reject in zip(values, failures[b]):
                if x > limit:
                    reject.add(n)
            if values[0] <= limit < values[2]:
                print(series, *key, *(f"{float(v):.5f}" for v in values))
    for mode, results in failures.items():
        print(mode, *(starts_at(bad, REPS) for bad in results))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    run()
