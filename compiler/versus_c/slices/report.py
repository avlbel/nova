"""Audit eligibility without retroactively changing the original participant scores."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.fields.case import ARMS, SEATS
from trials.fields.measure import ORDERS, final_programs, qualifies
from trials.fields.score import tables
from versus_c.calls.measure import read
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.slices.measure import HERE, HIGH, suite


def audit():
    study = suite()
    raw = study.replay(HERE / "native")
    stats = {}
    for key, rows in raw.items():
        name, tool, order, base, mode = key
        assert mode == "mask"
        ratio = median(y / x for x, y, *_ in rows)
        peak = max(r[-1] for r in rows)
        stats.setdefault((name, tool, base), {})[order] = (ratio, peak)
    return stats, raw


def interval(xs):
    return [round(100 * (op(xs) - 1), 2) for op in (min, median, max)]


def report():
    stats, raw = audit()
    costs, _ = tables()
    apps, owners = final_programs()
    assert len(owners) == 54 and len([m for m in apps if m.startswith("nova_")]) == 13
    builds = read(HERE / "native" / "builds.csv")
    cases = sorted(set(n for n, _, _ in stats))
    for tool in TOOLCHAINS:
        print(tool, "base to mask / C to mask (paired %, orders)", *ORDERS)
        accepted = set()
        for name in cases:
            if qualifies(stats[name, tool, "c"], 1.10):
                accepted.add(name)
            print(
                name,
                *[
                    round(100 * (stats[name, tool, b][o][0] - 1), 2)
                    for b in ("base", "c")
                    for o in ORDERS
                ],
                name in accepted,
            )
        for group in (set(cases) - HIGH, HIGH):
            for b in ("base", "c"):
                ratios = [stats[n, tool, b][o][0] for n in group for o in ORDERS]
                split = []
                for flip in (0, 1):
                    split.append(
                        interval(
                            [
                                median(
                                    y / x for x, y, f, *_ in raw[n, tool, o, b, "mask"] if f == flip
                                )
                                for n in group
                                for o in ORDERS
                            ]
                        )
                    )
                print(
                    "high" if group == HIGH else "bounded",
                    b,
                    len(ratios),
                    interval(ratios),
                    "at least 5% faster",
                    sum(v <= 0.95 for v in ratios),
                    "over 5% slower",
                    sum(v > 1.05 for v in ratios),
                    "AB BA",
                    *split,
                )
        for variant in ("c", "base", "mask"):
            selected = [r for r in builds if r["tool"] == tool and r["mode"] == variant]
            print(
                variant,
                "bytes ms",
                median(int(r["size"]) for r in selected),
                round(median(int(r["ns"]) for r in selected) / 1e6, 2),
            )
        print("peak KiB", max(r[-1] for key, rows in raw.items() if key[1] == tool for r in rows))
        for arm in ARMS:
            total = sum(int(r["total"]) for r in costs if r["arm"] == arm)
            n = sum(
                app.removeprefix("nova_") in accepted
                for (seat, _), app in owners.items()
                if SEATS[seat][2] == arm
            )
            print("simulated", arm, n, round(total / n, 2) if n else None)


if __name__ == "__main__":
    report()
