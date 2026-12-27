"""Reconstruct per-request wall sums, role balance and gates without the schedule."""

from collections import Counter, defaultdict
import csv
from decimal import Decimal
from itertools import product
import json
from pathlib import Path
import sys


def middle(xs):
    a = sorted(xs)
    assert a and not len(a) % 2
    i = len(a) // 2
    return (a[i-1] + a[i]) / 2


def check(directory, summary):
    meta = json.loads((directory / "manifest.json").read_text())
    counts = dict(small1=1, small2=2, small4=4, small8=8, small16=16, mixed=16, invalid=16, large=4)
    tags = ("owner-gcc", "owner-clang", "counter-gcc", "counter-clang")
    roles = ("single", "series", "single2", "series2")
    rounds = meta["rounds"]
    assert rounds in range(8, 257, 8)
    half = rounds // 2
    groups = defaultdict(list)
    positions = Counter()
    forward = {}
    total = 0
    with (directory / "raw.csv").open(newline="") as stream:
        samples = csv.DictReader(stream)
        for r in range(rounds):
            seen = set()
            for group in range(32):
                data = {}
                for pos in range(4):
                    row = next(samples, None)
                    assert row
                    key = name, tag = row["name"], row["tag"]
                    role = row["role"]
                    assert name in counts and tag in tags and role in roles and role not in data
                    if pos == 0:
                        pair = key
                        assert pair not in seen
                        seen.add(pair)
                    assert key == pair
                    positions[r // 4, name, tag, role, pos] += 1
                    if r < half:
                        forward[r, group, pos] = name, tag, role
                    else:
                        assert forward[r-half, group, 3-pos] == (name, tag, role)
                    duration = peak = 0
                    mode = role.rstrip("2")
                    for i in range(counts[name] if mode == "single" else 1):
                        if i:
                            row = next(samples, None)
                        assert row and [row[k] for k in ("round", "name", "tag", "role", "index")] == [
                            str(r), name, tag, role, str(i)]
                        ns, rss = int(row["ns"]), int(row["rss_kib"])
                        assert ns > 0 and rss >= 0
                        status, out, err = meta["cases"][name][mode][i]
                        assert tuple(int(row[k]) for k in ("status", "stdout", "stderr")) == (status, out[0], err[0])
                        duration += ns
                        peak = max(peak, rss)
                        total += 1
                    data[role] = duration, peak
                groups[pair].append(data)
        assert next(samples, None) is None
    assert len(positions) == rounds * 128 and set(positions.values()) == {1}
    assert total == rounds * 600
    print(meta["series"], "launches", total)
    assert next(summary).split() == [meta["series"], meta["revision"], str(rounds)]
    assert next(summary).startswith("case tag single_us")
    passed = True
    for name, tag in product(counts, tags):
        rows = groups[name, tag]
        assert len(rows) == rounds
        def ratios(a, b):
            return [Decimal(p[a][0]) / p[b][0] for p in rows]
        xs = ratios("series", "single")
        by_order = [[], []]
        for p, ratio in zip(rows, xs, strict=True):
            keys = list(p)
            by_order[int(keys.index("single") > keys.index("series"))].append(ratio)
        assert len(by_order[0]) == len(by_order[1]) == half
        orders = list(map(middle, by_order))
        aa = [middle(ratios(k + "2", k)) for k in roles[:2]]
        values = [middle(xs), *orders, *aa]
        fields = next(summary).split()
        assert fields[:2] == [name, tag]
        for v, field in zip(values, fields[4:9], strict=True):
            assert abs(v - Decimal(field)) <= Decimal("0.000000050001")
        for i, key in enumerate(roles[:2]):
            t = middle([Decimal(p[key][0]) for p in rows]) / 1000
            assert abs(t - Decimal(fields[2+i])) <= Decimal("0.005001")
            samples = [p[key][1] for p in rows if p[key][1]]
            rss = f"{middle(samples):g}/{len(samples)}" if samples else "-"
            assert fields[9+i] == rss
        ok = (values[0] < Decimal(".80") and max(orders) < Decimal(".85")
              and all(Decimal(".95") <= x <= Decimal("1.05") for x in aa))
        if name in ("small16", "mixed"):
            passed &= ok
        print(name, tag, *(f"{v:.7f}" for v in values), "pass" if ok else "miss")
    result = "pilot only" if meta["series"] == "pilot" else str(passed)
    assert next(summary).strip() == "primary " + result
    print("primary", result)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    for arg in sys.argv[1:]:
        check(Path(arg), sys.stdin)
    assert sys.stdin.read() in ("", "matched manifests\n")
