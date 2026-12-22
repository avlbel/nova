"""Post-measurement sensitivity analysis. Keep the paired build and all four runs together."""

from collections import defaultdict
from math import inf
from random import Random
from statistics import median, quantiles

from digit_cost import SEEDS, db, schedule, balance


def pct(v):
    return round(100 * (v - 1), 2)


def percentiles(values):
    q = quantiles(values, n=100, method="inclusive")
    return [round(x, 2) for x in (q[4], q[94])]


def inspect(folder, seed):
    groups = defaultdict(list)
    for r, expected in zip(
        db.runtime.read(folder / "timing.csv"), schedule(seed), strict=True
    ):
        assert (int(r["round"]), r["app"], (r["a"], r["b"]), r["order"]) == expected
        row = {k: int(v) for k, v in r.items() if k[0] in "AB"}
        row["order"] = r["order"]
        groups[r["app"], r["a"], r["b"]].append(row)

    for (app, a, b), rows in sorted(groups.items()):
        if a != b:
            continue
        for j in "0123":

            def ratios(part, key):
                def metric(r, side):
                    k = r[side + "kernel" + j]
                    f = r[side + "full" + j]
                    return dict(full=f, kernel=k, outside=f - k)[key]

                return pct(median(metric(r, "B") / metric(r, "A") for r in part))

            full = ratios(rows, "full")
            if abs(full) > 5:
                split = [
                    ratios([r for r in rows if r["order"] == order], "full")
                    for order in ("AB", "BA")
                ]
                print(
                    app,
                    b,
                    j,
                    "self full",
                    full,
                    "orders",
                    split,
                    "kernel",
                    ratios(rows, "kernel"),
                    "outside",
                    ratios(rows, "outside"),
                )

    rng = Random(seed + 50000)
    for (app, a, b), rows in sorted(groups.items()):
        if a.removeprefix("cl_") != "ir":
            continue
        ab, ba = ([r for r in rows if r["order"] == order] for order in ("AB", "BA"))
        assert len(ab) == len(ba) == 16
        crosses, gains = [], []
        for _ in range(5000):
            draw = [*rng.choices(ab, k=16), *rng.choices(ba, k=16)]
            cost, gain, n = balance(draw)
            crosses.append(n if n is not None else inf)
            gains.append(gain / 1000)
        noise = balance(groups[app, b, b])[1] / 1000
        print(
            app,
            b,
            "gain_us",
            percentiles(gains),
            "break_even",
            percentiles(crosses),
            "no_gain",
            crosses.count(inf),
            "self_us",
            round(noise, 2),
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    for folder, seed in zip(("digit_cost19", "digit_cost19_repeat"), SEEDS):
        print(folder)
        inspect(db.HERE / folder, seed)
