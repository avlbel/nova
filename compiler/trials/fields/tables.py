"""Descriptive tables. Preserve the release and the contract packet as units of analysis."""

from collections import Counter
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.fields.measure import HERE, ORDERS, REPS, REFERENCES, final_programs, replay
from trials.fields.score import tables
from versus_c.calls.measure import read


def report():
    apps, _ = final_programs()
    owners, stats = replay(HERE / "native")
    costs, _ = tables()
    print("wire substitutions and observed link vs full")
    for block in range(6):
        group = {r["arm"]: r for r in costs if int(r["block"]) == block}
        a, b = group["full"], group["link"]
        assert int(a["swap"]) == -int(b["swap"])
        print(
            block,
            *(int(group[k]["total"]) for k in ("tests", "full", "link")),
            b["swap"],
            int(a["total"]) - int(b["total"]),
        )
    print("mode builds microseconds_min_max delta_min_max max_peak_KiB build_ms bytes")
    builds = read(HERE / "native" / "builds.csv")
    pairs = read(HERE / "native" / "timing.csv")
    for mode in (*REFERENCES, "nova"):
        subset = [b for b in builds if b["mode"] == mode]
        times = [r for r in pairs if apps[r["name"]][1] == mode]
        latency = []
        deltas = []
        for b in subset:
            for o in ORDERS:
                latency.append(
                    median(
                        int(r["ns_app"]) / REPS / 1000
                        for r in times
                        if (r["name"], r["order"]) == (b["name"], o)
                    )
                )
                deltas.append((stats[b["name"]][o][0] - 1) * 100)
        print(
            mode,
            len(subset),
            round(min(latency), 3),
            round(max(latency), 3),
            round(min(deltas), 2),
            round(max(deltas), 2),
            max(int(r["peak_app"]) for r in times),
            round(median(int(r["ns"]) for r in subset) / 1e6, 2),
            median(int(r["size"]) for r in subset),
        )
    print("name participants", *ORDERS)
    for name, n in sorted(Counter(owners.values()).items()):
        print(name, n, *[round((stats[name][o][0] - 1) * 100, 2) for o in ORDERS])


if __name__ == "__main__":
    report()
