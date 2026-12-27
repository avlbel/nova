"""Descriptive subsets after the registered comparison. Keep every original cell."""
from statistics import median

import timed
from common import ROOT, TASKS, summary
from price import replay, SEEDS

MAIN = ("gcc-normal", "clang-normal", "gcc-haswell", "clang-haswell")
CASES = TASKS[:-1]


def show(values):
    return " ".join(f"{x:.4f}" for x in values)


def report(i):
    costs, units = replay(ROOT / f"price{i+1}", SEEDS[i])
    groups, _, _ = timed.replay(ROOT / ("first", "repeat")[i], timed.SEEDS[i], units)
    values = {key: summary(pairs)[0] for key, pairs in groups.items()}
    for phase in ("generate", *MAIN, "gcc-scalar", "clang-scalar"):
        print("cost", phase, show(summary(costs[k, phase, "map"])[0] for k in TASKS))
    for p in MAIN:
        for a in ("base", "c", "small"):
            limit = 1.05 if a == "base" else 1.10
            cells = {(t, n, order): v for (profile, t, n, order, x, y), v in values.items()
                     if (profile, x, y) == (p, a, "map") and t in CASES}
            for label, choice in (("all", set(timed.REPS)), ("positive", set(timed.REPS)-{0}),
                                  ("two_or_more", set(timed.REPS)-{0,1}), ("short", {31})):
                data = [v for (_, n, _), v in cells.items() if n in choice]
                print("cells", p, a, label, len(data), sum(v > limit for v in data),
                      show((min(data), median(data), max(data))))
            for t in CASES:
                if a == "base":
                    pairs = groups[p, t, 0, "fresh", a, "map"]
                    print("empty-ns", p, t, *(median(col) for col in zip(*pairs)))
                print("case", p, a, t, show((median(v for (k, _, _), v in cells.items() if k == t),
                    cells[t,1,"fresh"], cells[t,31,"fresh"], cells[t,31,"sorted"],
                    cells[t,1024,"fresh"], cells[t,8191,"fresh"])))
    for task in TASKS:
        for mode in ("c","base","map","small", *timed.foreign.MODES):
            if task == "branch" and mode == "small":
                continue
            print("external", task, mode, show(values["gcc-haswell",task,n,"fresh","c",mode]
                                               for n in timed.EXTRA))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for index in range(2):
        print("series", index+1)
        report(index)
