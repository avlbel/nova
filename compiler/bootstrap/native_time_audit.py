"""Recompute the admission gate from raw CSV without the measurement module."""

import csv
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path
import sys


def middle(xs):
    a = sorted(xs)
    assert len(a) in (16, 64)
    i = len(a) // 2
    return (a[i - 1] + a[i]) / 2


def check(directory):
    meta = json.loads((directory / "manifest.json").read_text())
    rounds = 8 if meta["series"] == "pilot" else 32
    labels = "small parser generator early late range loan loan_end cycle profile check empty utf8 oversize checker".split()
    roles = {cc + "-" + name + suffix for cc in ("gcc", "clang")
             for name in ("check", "emit") for suffix in ("", "2")}
    assert set(meta["cases"]) == set(labels)
    with (directory / "raw.csv").open(newline="") as stream:
        samples = list(csv.DictReader(stream))
    assert len(samples) == rounds * 2 * len(labels) * 8
    forward = {}
    groups = defaultdict(list)
    placement = Counter()
    for i, row in enumerate(samples):
        direction, offset = divmod(i, len(samples) // 2)
        r, within = divmod(offset, 8 * len(labels))
        name, role = row["name"], row["role"]
        assert row["order"] == ("ba" if direction else "ab") and r == int(row["round"])
        assert name in labels and role in roles
        if within % 8 == 0:
            current = {}
            groups[name].append(current)
        assert groups[name][-1] is current and role not in current
        current[role] = int(row["ns"])
        assert current[role] > 0 and int(row["rss_kib"]) >= 0
        if direction == 0:
            forward[offset] = name, role
        else:
            assert forward[offset ^ 7] == (name, role)
        placement[direction, r // 8, name, role, within % 8] += 1
        status, out, err = meta["cases"][name]["check" if "check" in role else "emit"]
        assert tuple(int(row[k]) for k in ("status", "stdout", "stderr")) == (status, out[0], err[0])
    assert len(placement) == len(samples) and set(placement.values()) == {1}
    passed = True
    for name in labels:
        blocks = groups[name]
        assert len(blocks) == 2 * rounds and all(set(b) == roles for b in blocks)
        for cc in ("gcc", "clang"):
            a, b = cc + "-check", cc + "-emit"
            tests = [(a, b), (a + "2", a), (b + "2", b)]
            vals = [middle(Decimal(block[x]) / block[y] for block in blocks) for x, y in tests]
            if name in ("parser", "checker", "generator"):
                passed &= vals[0] < Decimal(".9") and all(Decimal(".9") <= x <= Decimal("1.1")
                                                           for x in vals[1:])
            print(name, cc, *(f"{v:.5f}" for v in vals))
    print("gate", meta["series"], "pilot only" if rounds == 8 else passed)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    for arg in sys.argv[1:]:
        check(Path(arg))
