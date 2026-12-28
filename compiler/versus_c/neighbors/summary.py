"""Read-only prices for the original successful texts under other execution paths."""
import argparse
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import timing
import cost
import native
import score


@dataclass
class Panel:
    ratios: list
    peak: int
    vs_opt: float
    low: float
    high: float
    noise: bool

    @property
    def worst(self):
        return max(self.ratios)

    @property
    def candidate(self):
        return (not self.noise and self.worst <= 1.10 and self.peak <= 32768
                and self.vs_opt <= 1.05)


def sensitivity(pairs):
    sides = [sorted(p.ratio for p in pairs if p.flip == f) for f in (0,1)]
    assert len(sides[0]) == len(sides[1]) >= 2
    return (median(sides[0][:-1] + sides[1][:-1]),
            median(sides[0][1:] + sides[1][1:]))


def report(runs, cc, task, mode):
    ratios, opt, bounds, peaks = [], [], [], []
    noise = False
    for series in runs:
        for order in timing.ORDERS:
            pairs = series.pairs[cc, task, mode, order]
            ref = series.pairs[cc, task, "opt", order]
            ratios.append(median(p.ratio for p in pairs))
            opt.append(median(p.ratio for p in ref))
            peaks.append(max(p.peak_app for p in pairs))
            bounds.append(sensitivity(pairs))
            noise |= (cc, task, order) in series.noise
    lo, hi = map(max, zip(*bounds))
    assert lo <= max(ratios) <= hi
    return Panel(ratios, max(peaks), max(x/y for x,y in zip(ratios,opt)), lo, hi, noise)


def original():
    _, programs, sessions = score.evaluate()
    assert all(len(programs[t]) == 1 for t in timing.TASKS)
    table = native.read(timing.BUNDLE/"scores.csv")
    data = []
    for row, (details, _) in zip(table, sessions, strict=True):
        assert all(row[k] == str(v) for k,v in details.items())
        data.append({**details, **{k:int(row[k]) for k in ("preparation", "charged", "total")}})
    return data


def prices(data, panels):
    print("cc method limit wins0 wins1 price0 price1 E_noise R_noise")
    for cc in timing.CC:
        for mode in ("b4", "nova", "opt", "safe", "carry", "peel", "reload"):
            cells = {}
            for task in timing.TASKS:
                method = "carry" if task == "R" and mode in ("peel", "reload") else mode
                cells[mode, task, 0] = panels[cc, task, method]
            runtime = {k:(cell.worst, cell.peak) for k,cell in cells.items()}
            for limit in cost.LIMITS:
                arms = [cost.arm(data, flag, runtime, mode, limit) for flag in (0,1)]
                print(cc, mode, f"{limit:.2f}", *(s["wins"] for s in arms),
                      *(cost.fmt(s["price"]) for s in arms), *(int(c.noise) for c in cells.values()))


def result(first, repeat):
    runs = [timing.replay(first, False), timing.replay(repeat, True)]
    assert runs[0].machine == runs[1].machine
    panels = {}
    print("cc task mode random1 grouped1 random2 grouped2 peak_KiB worst vs_opt low high noise "
          "text1 text2 object_text1 object_text2 elf_match candidate")
    for key, base in runs[0].builds.items():
        cc, task, mode = key
        p = panels[key] = report(runs, *key)
        second = runs[1].builds[key]
        assert base["source"] == second["source"]
        print(*key, *(f"{v:.5f}" for v in p.ratios), p.peak,
              *(f"{v:.5f}" for v in (p.worst, p.vs_opt, p.low, p.high)), int(p.noise),
              base["text"], second["text"], base["lib_text"], second["lib_text"],
              int(base["binary"] == second["binary"]),
              int(p.candidate) if mode in ("safe","carry","peel","reload") else "-")
    print("cc task mode random1_us grouped1_us random2_us grouped2_us")
    for key in panels:
        samples = [median(p.ns_app for p in r.pairs[(*key,o)])/timing.REPS/1000
                   for r in runs for o in timing.ORDERS]
        print(*key, *(f"{v:.2f}" for v in samples))
    prices(original(), panels)
    return panels


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--first", type=Path, default=timing.HERE/"first")
    parser.add_argument("--repeat", type=Path, default=timing.HERE/"repeat")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    result(args.first, args.repeat)
