"""Registered per-cell tests, including zero-work intervals in absolute ns."""
import argparse
from statistics import median

import short_price
import short_run
from common import ROOT, TASKS, summary

CHANGED = ("early", "shared")
APPLIED = TASKS[:-1]
LIMITS = {"base": 1.05, "early": 1.05, "c": 1.10, "small": 1.10}


def starts_at(failed, domain):
    return next((n for n in sorted(domain) if n > max(failed, default=0)), None)


def display(values):
    return " ".join(f"{x:.4f}" for x in values)


def review(i, cells):
    name = f"short{i+1}"
    costs, price = short_price.replay(ROOT/f"short-cost{i+1}", short_price.SEEDS[i])
    groups, builds, peaks = short_run.replay(ROOT/name, short_run.SEEDS[i], price)
    print(name, "apps", len(builds), "peak", max(peaks.values()), "pairs", sum(map(len, groups.values())))
    ratios = {}
    noisy = set()
    for key, pairs in sorted(groups.items()):
        p, t, n, order, a, b = key
        stats = summary(pairs)
        ratios[key] = r = stats[0]
        if n and a == b and not .95 <= r <= 1.05:
            noisy.add((p, t, n, order))
            print("noise", *key, f"{r:.4f}")
        if cells:
            print("cell", *key, *(f"{median(col):.1f}" for col in zip(*pairs)), display(stats))
    print("noisy groups with work", len(noisy))
    reject = {m: set() for m in CHANGED}
    for p in short_run.PROFILES:
        target = p.endswith("-haswell")
        for t in APPLIED:
            old = median(a for a, _ in groups[p,t,0,"fresh","map","early"])
            for mode in CHANGED:
                pairs = groups[p,t,0,"fresh","base",mode]
                base, ns = (median(col) for col in zip(*pairs))
                print("empty", p, t, mode, base, old, ns,
                      "time-ok" if ns <= 1000 and ns*100 <= old else "not-elided")
        for a, b in short_run.PAIRS:
            if b not in CHANGED or a not in LIMITS:
                continue
            all_cells = {(t, n, order): r for (profile, t, n, order, x, y), r in ratios.items()
                         if n and t in APPLIED and (profile, x, y) == (p, a, b)}
            failed = {k: v for k, v in all_cells.items() if v > LIMITS[a]}
            worst = max(all_cells, key=all_cells.get)
            print("positive", p, a, b, len(failed), "of", len(all_cells), "worst", *worst,
                  f"{all_cells[worst]:.4f}", "medians by task",
                  display(median(v for (task, _, _), v in all_cells.items() if task == t)
                          for t in APPLIED))
            if target:
                reject[b].update(n for (_, n, _) in failed)
                print("failed lengths", p, b, "vs", a, sorted({n for _, n, _ in failed}))
    for phase in short_price.PHASES:
        for a, b in short_price.PAIRS:
            data = [summary(costs[t, phase, a, b])[0] for t in TASKS]
            print("cost", phase, a, b, display(data))
    for mode in CHANGED:
        print("suffix", mode, starts_at(reject[mode], short_run.REPS))
    return reject, builds


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cells", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    (x, ma), (y, mb) = (review(i, args.cells) for i in range(2))
    print("executable changed", [k for k in ma if ma[k]["binary"] != mb[k]["binary"]])
    for m in CHANGED:
        print("both series", m, starts_at(x[m] | y[m], short_run.REPS))
