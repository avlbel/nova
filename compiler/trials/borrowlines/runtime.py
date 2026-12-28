"""Summarize checked timing records. Do not select a preferred submitted program."""
from collections import defaultdict
from statistics import median

from common import ROOT, TASKS
import bench


def review():
    native = bench.native
    results = bench.results()
    runs = {folder:native.replay(ROOT/folder,seed,bench.PROGRAMS)
            for folder,seed in zip(native.SERIES,native.SEEDS,strict=True)}
    builds, times = defaultdict(list), defaultdict(list)
    for folder in runs:
        for row in native.read(ROOT/folder/"builds.csv"):
            builds[row["mode"]].append(row)
        for row in native.read(ROOT/folder/"timing.csv"):
            times[folder,row["name"],row["order"]].append(row)
    for mode in builds:
        entries = builds[mode]
        pairs = []
        for t in TASKS:
            rows = {k:v for k,v in results.items() if k[:2]==(mode,t)}
            ratios = []
            app_us = []
            flips = []
            for key, (worst,peak) in rows.items():
                for folder,run in runs.items():
                    for order in native.ORDERS:
                        timings = times[folder,native.name(key),order]
                        pairs.extend(timings)
                        ratios.append(run[(*key,order)][0])
                        app_us.append(median(int(r["ns_app"]) for r in timings)/(1000*native.REPS))
                        for direction in ("0","1"):
                            subset = [r for r in timings if r["flip"]==direction]
                            assert len(subset)==native.ROUNDS//2
                            flips.append(median(int(r["ns_app"])/int(r["ns_c"]) for r in subset))
            success = sum(r<=1.10 and p<=32768 for r,p in rows.values())
            print(mode, t, f"{success}/{len(rows)}", "ratio", interval(ratios),
                  "by flip", interval(flips), "us", interval(app_us))
        print(mode, "pairs",len(pairs), "KiB",max(int(r["peak_app"]) for r in pairs),
              "size",interval([int(r["size"]) for r in entries]),
              "ms",interval([int(r["ns"])/1e6 for r in entries]),
              "child",interval([int(r["child_ns"])/1e6 for r in entries]))
    assert len(times)==4*len(results)


def interval(xs):
    return f"{min(xs):.5f}..{max(xs):.5f}"


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    review()
