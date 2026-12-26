"""Recompute the selected-input report from complete rounds indexed by key."""

from argparse import ArgumentParser
from collections import Counter
import csv
from itertools import product
import json
from pathlib import Path
from statistics import median

import indexed_audit as audit

HERE = Path(__file__).resolve().parent
NAMES = ["self", "bad4096", "tree", "indexedModule", "nestedLet16", "readResult16"]


def check(folder):
    full = json.loads((HERE / "result-cost/host.json").read_text())
    meta = json.loads((folder / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["seed"] == 29756 and meta["rounds"] == 56
    assert meta["builds"] == full["builds"]
    assert meta["docs"] == {name: full["docs"][name] for name in NAMES}
    sizes = dict(audit.SIZES, locals=8, localModule=1, results=8, resultModule=1)
    signatures = audit.answers(full, sizes, "let-results")
    points, slots = {}, Counter()
    with (folder / "run.csv").open() as stream:
        for i, row in enumerate(csv.DictReader(stream)):
            order = row["order"]
            turn, name, key = int(row["round"]), row["name"], row["key"]
            assert order == ("ab" if i < 2352 else "ba")
            assert turn == i // 42 % 56 and name in NAMES and key in audit.LABELS
            assert row["answer"] == signatures[name, key.replace("repeat", "old")]
            slots[order, name, key, i % 7] += 1
            user, system = int(row["user_us"]), int(row["system_us"])
            assert min(user, system) >= 0
            cpu = user + system
            values = int(row["ns"]), cpu, int(row["kib"])
            assert min(values) > 0 and (order, turn, name, key) not in points
            points[order, turn, name, key] = values
    assert len(points) == 4704 and len(slots) == 588 and set(slots.values()) == {8}
    print("counts", len(points), 56)
    print("order cc name metric new/old repeat/old max/min")
    failures = []
    larger = 0
    for order, cc, name in product(("ab", "ba"), ("gcc", "clang"), NAMES):
        ratios = [[], [], []]
        for j in range(56):
            triples = [points[order, j, name, variant + "-" + cc]
                       for variant in ("old", "new", "repeat")]
            for k, (a, b, c) in enumerate(zip(*triples, strict=True)):
                ratios[k].append((b / a, c / a, max(a, c) / min(a, c)))
        metrics = [list(map(median, zip(*rows, strict=True))) for rows in ratios]
        larger += metrics[0][2] > metrics[1][2]
        for metric, row in zip(("wall", "cpu", "rss"), metrics, strict=True):
            for variant, value in zip(("new", "repeat"), row[:2], strict=True):
                if value > 1.10:
                    failures.append((order, cc, metric, "text/" + name, variant, value))
                if name == "indexedModule" and value > 1.05:
                    failures.append((order, cc, metric, "group/self", variant, value))
            print(order, cc, name, metric, *(f"{value:.5f}" for value in row))
    print("wall_larger", larger, 24)
    print("exceeded", len(failures))
    for failure in failures:
        print(*failure)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    check(opt.parse_args().folder)
