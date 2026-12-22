"""Independently repeat D114 maxima using the D110 sampling rule."""

import os

import local_time as lt
from wide_repeat import RepeatChecks, levels, pct, runtime, select, wc, worst


class Repeat(RepeatChecks, lt.Study):
    def cells(self):
        return sorted(set(super().cells()) | self.signals.keys())

    def summary(self, groups):
        super().summary(groups)
        for key, old in sorted(self.signals.items()):
            new = runtime.ratios(groups[key])
            print("signal", *key, pct(old[0]), pct(new[0]), list(map(pct, new[1:])))


def make(p, neighbors, variant):
    parent = runtime.HERE / f"local_{variant}19"
    first = lt.make(p, neighbors)
    ratios = {k: runtime.ratios(v) for k, v in first.replay(parent).items()}
    repeat = Repeat(first.cases, 201469 + neighbors, 80, first.driver_bytes)
    repeat.kind, repeat.version, repeat.neighbors = first.kind, 19, neighbors
    repeat.signals = {
        k: r for k, r in ratios.items() if k[3] == k[4] and not 0.95 <= r[0] <= 1.05
    }
    repeat.selected = select(ratios, neighbors)
    for base, gap, _ in wc.positions(neighbors):
        key = worst(ratios, f"{base}{gap}", "old" + base)
        repeat.selected[key] = ratios[key]
    repeat.parent, repeat.previous = parent, first.previous
    return repeat


if __name__ == "__main__":
    variant = os.getenv("WIDE", "solo")
    if variant not in ("solo", "neighbors"):
        raise ValueError("use WIDE=solo or WIDE=neighbors")
    with levels.profiles(lt.Profile) as p:
        study = make(p, variant == "neighbors", variant)
        runtime.cli(study, runtime.HERE / f"local_repeat_{variant}19", study.summary)
