"""Combine validated direct comparisons without dividing separate medians."""
from collections import defaultdict
from statistics import median

from runpacks import HERE, SEEDS, native, replay


def span(values, decimals=5):
    return f"{min(values):.{decimals}f}..{max(values):.{decimals}f}"


def main():
    stats = defaultdict(list)
    costs = defaultdict(list)
    for folder, seed in zip(native.SERIES, SEEDS, strict=True):
        base = HERE / folder
        verified = replay(base, seed)
        events = defaultdict(list)
        for row in native.read(base / "timing.csv"):
            events[row["name"], row["reference"], row["order"]].append(row)
        for (mode, task, i, ref, order), (ratio, peak) in verified.items():
            group = events.pop((native.name((mode, task, i)), native.name((ref, task, 0)), order))
            micros = median(int(r["ns_app"]) for r in group) / native.REPS / 1000
            halves = [median(int(r["ns_app"]) / int(r["ns_c"]) for r in group
                             if int(r["flip"]) == j) for j in (0, 1)]
            stats[mode, ref, task].append((i, ratio, peak, micros, halves))
        assert not events
        for row in native.read(base / "builds.csv"):
            costs[row["mode"]].append(row)
    for (mode, ref, task), rows in sorted(stats.items()):
        idx, ratios, peaks, us, halves = zip(*rows)
        assert len(rows) == 4 * len(set(idx))
        failed = {i for i, r, p, _, _ in rows if r > 1.10 or p > 32*1024}
        print(mode, ref, task, f"{len(set(idx)-failed)}/{len(set(idx))}",
              span(ratios), span(us, 2), max(peaks), span(sum(halves, [])))
    for mode, rows in sorted(costs.items()):
        print(mode, "bytes", span([int(r["size"]) for r in rows], 0),
              "ms", span([int(r["ns"])/1e6 for r in rows], 2),
              "child", span([int(r["child_ns"])/1e6 for r in rows], 2))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
