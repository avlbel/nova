"""Recompute medians, direction and eligibility from integer rows, without the driver."""

import csv
from collections import defaultdict
from decimal import Decimal
from itertools import product
import json
from pathlib import Path
import sys


def middle(xs):
    a = sorted(xs)
    assert len(a) in (16, 32, 256, 512)
    i = len(a) // 2
    return (a[i - 1] + a[i]) / 2


def check(directory, summary):
    meta = json.loads((directory / "manifest.json").read_text())
    rounds = 16 if meta["series"] == "pilot" else 256
    labels = ("small parser generator early late range loan loan_end cycle profile check empty "
              "utf8 oversize checker owner_src common_check counter_src sensor stream").split()
    roles = {"-".join(fields) for fields in product(("owner", "counter"), ("gcc", "clang"),
                                                    ("check", "emit"), ("1", "2"))}
    assert set(meta["cases"]) == set(labels)
    groups = defaultdict(list)
    forward, placement = {}, set()
    with (directory / "raw.csv").open(newline="") as stream:
        samples = csv.DictReader(stream)
        for i, row in enumerate(samples):
            direction, offset = divmod(i, 16 * rounds * len(labels))
            r, within = divmod(offset, 16 * len(labels))
            name, role = row["name"], row["role"]
            assert row["order"] == ("ba" if direction else "ab") and r == int(row["round"])
            assert name in labels and role in roles
            if within % 16 == 0:
                current = {}
                groups[name].append(current)
            assert groups[name][-1] is current and role not in current
            current[role] = int(row["ns"])
            assert current[role] > 0 and int(row["rss_kib"]) >= 0
            if direction == 0:
                forward[offset] = name, role
            else:
                assert forward[offset ^ 15] == (name, role)
            placement.add((direction, r // 16, name, role, within % 16))
            profile, _, mode, _ = role.split("-")
            status, out, err = meta["cases"][name][profile + "-" + mode]
            assert tuple(int(row[k]) for k in ("status", "stdout", "stderr")) == (status, out[0], err[0])
    assert len(placement) == i + 1 == 2 * rounds * 16 * len(labels)
    lines = iter(summary)
    assert next(lines).split() == [meta["series"], meta["revision"], str(i + 1)]
    assert next(lines).startswith("case cc cmd ")
    passed = True
    print(meta["series"], "points", i + 1)
    for name in labels:
        blocks = groups[name]
        assert len(blocks) == 2 * rounds and all(set(b) == roles for b in blocks)
        for cc, cmd in product(("gcc", "clang"), ("check", "emit")):
            a, b = [f"{p}-{cc}-{cmd}-1" for p in ("owner", "counter")]
            by_order = [[], []]
            for block in blocks:
                index = int(list(block).index(a) > list(block).index(b))
                by_order[index].append(Decimal(block[b]) / block[a])
            assert len(by_order[0]) == len(by_order[1]) == rounds
            overall = middle(by_order[0] + by_order[1])
            orders = [middle(half) for half in by_order]
            repeats = [middle(Decimal(block[key[:-1] + "2"]) / block[key] for block in blocks)
                       for key in (a, b)]
            vals = [overall, *orders, *repeats]
            fields = next(lines).split()
            assert fields[:3] == [name, cc, cmd]
            for value, pos in zip(vals, (6, 8, 9, 10, 11), strict=True):
                assert abs(value - Decimal(fields[pos])) <= Decimal("0.000000050001")
            controls = all(Decimal(".95") <= x <= Decimal("1.05") for x in repeats)
            ok = overall <= Decimal("1.05") and max(orders) <= Decimal("1.10") and controls
            if name in ("parser", "checker", "generator", "owner_src", "common_check", "counter_src"):
                passed &= ok
            print(name, cc, cmd, *(f"{v:.7f}" for v in vals), "pass" if ok else "miss",
                  "fast" if controls and max(overall, *orders) < Decimal(".95") else "-")
    result = "pilot only" if rounds == 16 else str(passed)
    assert next(lines).strip() == "large " + result
    print("large", result)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    for arg in sys.argv[1:]:
        check(Path(arg), sys.stdin)
    assert sys.stdin.read() in ("", "matched manifests\n")
