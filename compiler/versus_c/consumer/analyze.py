"""Audit timing and generation logs, including matches of independently built objects."""
import argparse
from statistics import median

import price
import timed
from common import ROOT, TASKS, PROFILES, summary


def report(index, verbose):
    path = ROOT / ("repeat" if index else "first")
    costs, units = price.replay(ROOT / f"price{index+1}", price.SEEDS[index])
    groups, apps, peaks = timed.replay(path, timed.SEEDS[index], units)
    print(path.name, "pairs", sum(map(len, groups.values())), "applications", len(apps),
          "peak", max(peaks.values()))
    values = {}
    controls = []
    for key, pairs in groups.items():
        profile, task, n, order, a, b = key
        ratio, lo, hi = summary(pairs)
        values[key] = ratio
        if a == b and not .95 <= ratio <= 1.05:
            controls.append((*key, f"{ratio:.4f}"))
        if verbose:
            scale = timed.REPS[n]
            print("cell", *key, *(f"{median(col)/scale:.3f}" for col in zip(*pairs)),
                  *(f"{x:.4f}" for x in (ratio, lo, hi)))
    print("control", len(controls))
    for control in sorted(controls):
        print("noise", *control)
    for profile in PROFILES:
        for task in TASKS:
            row = []
            for a, b in (("base", "map"), ("c", "map"), ("small", "map"), ("c", "base"),
                         ("c", "small"), ("base", "shape"), ("base", "width")):
                data = [v for (p, t, _, _, x, y), v in values.items()
                        if (p, t, x, y) == (profile, task, a, b)]
                if not data:
                    continue
                at31 = values[profile, task, 31, "fresh", a, b]
                row.append(f"{b}/{a} {median(data):.4f} {max(data):.4f} {at31:.4f}")
            print(profile, task, *row)
            if profile == "gcc-haswell":
                for mode in ("c", "base", "map", "small", *timed.foreign.MODES):
                    if (profile, task, mode) not in apps:
                        continue
                    app = apps[profile, task, mode]
                    print("versus", task, mode, *(
                        f"{values[profile, task, n, 'fresh', 'c', mode]:.4f}" for n in timed.EXTRA),
                        "peak", peaks[profile, task, mode], "text", app["text"],
                        "bytes", app["bytes"], "build_ms", round(int(app["build_ns"])/1e6, 2))
    for name in ("normal", "haswell"):
        for cc in ("gcc", "clang"):
            profile = cc+"-"+name
            for pair in (("base", "map"), ("c", "map"), ("small", "map")):
                limit = 1.05 if pair[0] == "base" else 1.10
                selected = [(v, t, n, order) for (p, t, n, order, a, b), v in values.items()
                            if p == profile and t != "branch" and (a, b) == pair]
                count = sum(x[0] > limit for x in selected)
                print("limit", profile, *pair, count, "of", len(selected), "worst", *max(selected))
    print("generation/object self-checks beyond 5%")
    for (task, phase, mode), pairs in sorted(costs.items()):
        r = summary(pairs)[0]
        if mode == "base" and not .95 <= r <= 1.05:
            print("price-noise", task, phase, f"{r:.4f}")
    return units, apps


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cells", action="store_true", help="ns per sweep, median, Q1, Q3")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    a, b = (report(i, args.cells) for i in range(2))
    for label, x, y, field in (("objects", a[0], b[0], "digest"), ("executables", a[1], b[1], "binary")):
        print("distinct between series", label, [key for key, row in x.items() if y[key][field] != row[field]])
