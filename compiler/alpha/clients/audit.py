"""Reconstruct every scheduled pair and join whole-program time with all attempts."""
from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median
import sys

from measure import BASES, HERE, KINDS, N, PAIR, SEEDS, clients, schedule
from score import joined


def summarize(root, keys, seeds=SEEDS, assign=schedule):
    machine = json.loads((root / "machine.json").read_text())
    assert machine["affinity"] == [0] and machine["machine"] == "x86_64"
    lo, hi = machine["sensor_kib"]
    assert lo > 0 and 13 * 1024 <= hi - lo <= 17 * 1024
    previous = None
    facts, stats = [], []
    for i, seed in enumerate(seeds, 1):
        folder = root / str(i)
        rows = json.loads((folder / "builds.json").read_text())
        assert len(rows) == len(keys)
        signatures = {}
        for r in rows:
            assert r["time_ns"] > 0 and 0 < r["text"] < r["size"] and len(r["sha256"]) == 64
            signatures[r["task"], r["variant"]] = (r["size"], r["text"], r["sha256"])
            facts.append(dict(series=i, **r))
        assert set(signatures) == set(keys)
        if previous is not None:
            assert previous == signatures
        previous = signatures

        for control, name in [(True, "self"), (False, "pairs")]:
            groups = defaultdict(list)
            with (folder / (name + ".csv")).open() as f:
                reader = csv.reader(f)
                assert tuple(next(reader)) == PAIR
                for expected, line in zip(assign(keys, control, seed), reader, strict=True):
                    turn, task, kind, base, tag, order, *vals = line
                    assert (int(turn), task, kind, base, tag, order) == expected
                    a, b, ar, br = map(int, vals)
                    assert min(a, b, ar, br) > 0
                    groups[task, kind, base, tag].append((order, a, b, ar, br))
            for (task, kind, base, tag), group in sorted(groups.items()):
                assert len(group) == N
                ratios = {}
                for mode in ("AB", "BA", "all"):
                    v = [b / a for direction, a, b, _, _ in group if mode in (direction, "all")]
                    assert len(v) == N // (1 if mode == "all" else 2)
                    ratios[mode] = median(v)
                stats.append(dict(series=i, task=task, kind=kind, base=base, variant=tag,
                                  control=control, ratio=ratios["all"], ab=ratios["AB"], ba=ratios["BA"],
                                  a_ns=median(g[1] for g in group), b_ns=median(g[2] for g in group),
                                  a_rss=max(g[3] for g in group), b_rss=max(g[4] for g in group)))
    return facts, stats


def report(facts, stats):
    controls = [g for g in stats if g["control"]]
    groups = [g for g in stats if not g["control"]]
    low, high = min(g["ratio"] for g in controls), max(g["ratio"] for g in controls)
    bad = [g for g in controls if not .95 <= g["ratio"] <= 1.05]
    print("pairs", len(stats)*N, "self", len(controls)*N, "groups", len(controls),
          "min_max", low, high, "failed", len(bad))
    for g in bad:
        print("self", g)
    print("peak KiB", max(max(g["a_rss"], g["b_rss"]) for g in stats))
    print("variant builds median_ms min_text max_text min_size max_size")
    for group in (*BASES, "all_clients"):
        items = [r for r in facts if (r["variant"] not in BASES if group == "all_clients"
                                      else r["variant"] == group)]
        print(group, len(items), round(median(r["time_ns"] for r in items) / 1e6, 3),
              min(r["text"] for r in items), max(r["text"] for r in items),
              min(r["size"] for r in items), max(r["size"] for r in items))
    print("task kind base groups median_A_ms median_B_ms median_ratio min_ratio max_ratio")
    for name in "SUN":
        for k in KINDS:
            for base in BASES:
                items = [g for g in groups if (g["task"], g["kind"], g["base"]) == (name, k, base)]
                print(name, k, base, len(items),
                      round(median(g["a_ns"] for g in items) / 1e6, 4),
                      round(median(g["b_ns"] for g in items) / 1e6, 4),
                      *[round(fn(g["ratio"] for g in items), 4) for fn in (median, min, max)])
    actual = list(joined())
    for bases in [("byte",), BASES]:
        print("criteria", bases)
        for t in (1.10, 1.25, 1.50):
            for name in ("S", "U", "N", "all"):
                for mode in ("example", "card"):
                    entries = [s for s in actual if (name == "all" or s["task"] == name) and s["mode"] == mode]
                    successful = []
                    for entry in entries:
                        relevant = [g for g in groups if g["variant"] == entry["final"][:12]
                                    and g["task"] == entry["task"] and g["base"] in bases]
                        assert len(relevant) == len(bases) * len(KINDS) * len(SEEDS)
                        if entry["final_ok"] and all(g["ratio"] <= t and g["b_rss"] <= 32768
                                                     for g in relevant):
                            successful.append(entry["seat"])
                    cost = sum(s["input"] + s["output"] for s in entries)
                    price = cost / len(successful) if successful else None
                    print(t, name, mode, cost, len(successful), price, ",".join(successful) or "-")


def emit(stats):
    writer = csv.DictWriter(sys.stdout, fieldnames=stats[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(stats)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS audit.py RUN [--csv]")
    keys = list(clients()) + [(name, base) for name in "SUN" for base in BASES]
    facts, groups = summarize(Path(sys.argv[1]), keys)
    if len(sys.argv) == 3:
        assert sys.argv[2] == "--csv"
        emit(groups)
    else:
        report(facts, groups)
