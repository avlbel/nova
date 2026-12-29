"""Small tables quoted by README, from saved observations, including failed controls."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median

from forge import BASE, OTHERS
from records import table
from wq_measure import SEEDS

if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("measures", type=Path)
    p.add_argument("scores", type=Path)
    args = p.parse_args()
    cells = table(args.scores / "cells.csv")
    gates = table(args.scores / "gates.csv")
    builds = [r for seed in SEEDS for r in table(args.measures / f"builds-{seed}.csv")]
    print("task arm builds ELF median_ms[short,wide] median_ratio max_ratio peak_KiB build_ms bytes")
    for t in BASE:
        for arm in (*BASE[t], *OTHERS, "nova"):
            def keep(r, key="name"):
                return r["task"] == t and (r[key].startswith("n") if arm=="nova" else r[key]==arm)
            b = [r for r in builds if keep(r)]
            group = [r for r in cells if keep(r,"names") and r["base"] == BASE[t][0]]
            ratios = [float(r["ratio"]) for r in group]
            print(t, arm, len(b), len(set(r["sha"] for r in b)),
                  *(round(median(float(r["b_ns"]) for r in group if r["part"]==part)/1e6,3)
                    for part in ("short","wide")), round(median(ratios),4), round(max(ratios),4),
                  max(int(r["peak"]) for r in gates if keep(r)),
                  round(median(int(r["build_ns"]) for r in b)/1e6,1), round(median(int(r["bytes"]) for r in b)))
        for base in BASE[t]:
            q = [r for r in gates if r["task"]==t and r["name"].startswith("n") and r["base"]==base]
            print(t, base, "min/worst max/worst orders", min(float(r["worst"]) for r in q),
                  max(float(r["worst"]) for r in q), max(float(r["orders"]) for r in q))
    for r in cells:
        if r["base"]==r["names"] and not .95 <= float(r["ratio"]) <= 1.05:
            print("self", r["task"], r["block"], r["part"], r["seed"], r["ratio"])
