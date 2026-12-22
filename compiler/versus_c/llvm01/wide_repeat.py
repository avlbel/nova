"""Independently repeat prespecified maxima, retaining both sets of results."""

import os
from random import Random
from statistics import quantiles

import wide_time as wt
from wide_time import levels, pct, runtime, wc

CONTROLS = ("c", "llvm", "route", "joint", "current", "quad")


def worst(ratios, target, mode):
    candidates = (
        key
        for key in ratios
        if key[4] == target and key[3].rstrip("0123456789") == mode
    )
    return min(candidates, key=lambda key: (-ratios[key][0], key))


def select(ratios, neighbors):
    result = {}
    for base, gap, _ in wc.positions(neighbors):
        for mode in CONTROLS:
            key = worst(ratios, f"{base}{gap}", mode)
            result[key] = ratios[key]
    return result


def keys(selected):
    full = set(selected)
    for task, tool, order, a, b in selected:
        for mode in (a, b):
            full.add((task, tool, order, mode, mode))
    return sorted(full)


class RepeatChecks:
    def cells(self):
        return keys(self.selected)

    def schedule(self):
        rng = Random(self.seed)
        cells = self.cells()
        flips = {k: rng.sample([0, 1] * (self.rounds // 2), self.rounds) for k in cells}
        for i in range(self.rounds):
            for j, key in enumerate(rng.sample(cells, len(cells))):
                name, tool, order, a, b = key
                yield dict(
                    round=i,
                    position=j,
                    case=name,
                    tool=tool,
                    order=order,
                    a=a,
                    b=b,
                    flip=flips[key][i],
                )

    def prepare(self, tmp, sanitize=False, inspect=False):
        if sanitize:
            raise ValueError("use wide_time.py --sanitize")
        paths, builds = super().prepare(tmp, False, inspect)
        runtime.match(self.parent, builds)
        return paths, builds

    def replay(self, root):
        groups = super().replay(root)
        assert (
            runtime.read(root / "builds.csv") and self.selected.keys() <= groups.keys()
        )
        runtime.match(self.parent, runtime.read(root / "builds.csv"))
        return groups

    def summary(self, groups):
        ratios = {k: runtime.ratios(v) for k, v in groups.items()}
        controls = [r[0] for k, r in ratios.items() if k[3] == k[4]]
        assert len(controls) + len(self.selected) == len(groups)
        print(
            "pairs",
            sum(map(len, groups.values())),
            "noise",
            sum(not 0.95 <= v <= 1.05 for v in controls),
            "/",
            len(controls),
        )
        counts = [0, 0, 0, 0]
        for k, old in self.selected.items():
            new = ratios[k]
            limit = 1.05 if k[3].startswith("llvm") else 1.25
            qs = quantiles([b / a for a, b, *_ in groups[k]], method="inclusive")
            verdicts = (
                old[0] > limit,
                new[0] > limit,
                min(old[0], new[0]) > limit,
                min(*old, *new) > limit,
            )
            for i, yes in enumerate(verdicts):
                counts[i] += yes
            print(
                *k,
                pct(old[0]),
                pct(new[0]),
                list(map(pct, qs)),
                list(map(pct, new[1:])),
                list(map(int, verdicts)),
            )
        print("above limit old new both all splits", *counts)


class Repeat(RepeatChecks, wt.Study):
    pass


def make(p, neighbors, variant):
    parent = runtime.HERE / f"wide_{variant}19"
    first = wt.make(p, neighbors)
    ratios = {k: runtime.ratios(v) for k, v in first.replay(parent).items()}
    repeat = Repeat(first.cases, 201459 + neighbors, 80, first.driver_bytes)
    repeat.kind, repeat.version, repeat.neighbors = first.kind, 19, neighbors
    repeat.selected = select(ratios, neighbors)
    repeat.parent = parent
    return repeat


if __name__ == "__main__":
    variant = os.getenv("WIDE", "solo")
    if variant not in ("solo", "neighbors"):
        raise ValueError("use WIDE=solo or WIDE=neighbors")
    with levels.profiles(wt.Profile) as p:
        study = make(p, variant == "neighbors", variant)
        runtime.cli(study, runtime.HERE / f"wide_repeat_{variant}19", study.summary)
