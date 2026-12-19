"""Evaluate the registered B criteria, with elapsed time and RSS taken from the same runs."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from versus_c.residue.measure import experiment
from versus_c.residue.kernels import HERE, TOOLCHAINS


def ratio(rows):
    return median(b / a for a, b, *_ in rows)


def benefit(rows):
    half = len(rows) // 2
    ab = [r for r in rows if not r[2]]
    ba = [r for r in rows if r[2]]
    return ratio(rows) <= 0.95 and all(
        ratio(group) < 1 for group in (ab, ba, rows[:half], rows[half:])
    )


def report(groups):
    for tool in TOOLCHAINS:

        def edge(order, a, b):
            return groups["B", tool, order, a, b]

        orders = ("random", "grouped")
        for mode in ("base", "joint", "choose", "both"):
            stats = [edge(order, "c", mode) for order in orders]
            peak = max(r[4] for rows in stats for r in rows)
            print(
                tool,
                mode,
                "110%",
                all(ratio(rows) <= 1.10 for rows in stats) and peak <= 32768,
                "peak_KiB",
                peak,
            )
        for a, b in (
            ("base", "choose"),
            ("joint", "both"),
            ("base", "joint"),
            ("choose", "both"),
            ("base", "both"),
        ):
            print(tool, a, b, "benefit", all(benefit(edge(order, a, b)) for order in orders))
        for order in orders:
            r, s, t, u = (
                ratio(edge(order, a, b))
                for a, b in (
                    ("base", "choose"),
                    ("base", "joint"),
                    ("joint", "both"),
                    ("choose", "both"),
                )
            )
            print(
                tool,
                order,
                "larger effect of remainder on both edges",
                r < s and t < u,
                "both improve on both edges",
                max(r, s, t, u) < 1,
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report(experiment().replay(HERE / "native"))
