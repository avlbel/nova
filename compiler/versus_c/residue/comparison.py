"""Report transfer by workload, never choosing a winner per input."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from versus_c.residue.kernels import HERE, TOOLCHAINS
from versus_c.residue.transfer import experiment, FORMULAS
from versus_c.residue.verdict import benefit, ratio


def verdict(groups, tool, mode):
    wins = []
    losses = []
    short = []
    for name in FORMULAS:
        if name == "wide":
            continue
        rows = [groups[name, tool, order, "base", mode] for order in ("random", "grouped")]
        if all(map(benefit, rows)):
            wins.append(name)
        if max(map(ratio, rows)) > 1.05:
            losses.append(name)
        if ratio(groups[name, tool, "short", "base", mode]) > 1.05:
            short.append(name)
    return dict(passed=len(wins) >= 3 and not losses, wins=wins, losses=losses, short=short)


def report(groups):
    print("tool workload baseline candidate random grouped short (paired percentages)")
    for tool in TOOLCHAINS:
        for a, b in (
            ("base", "choose"),
            ("base", "offset"),
            ("base", "flag"),
            ("base", "united"),
            ("choose", "offset"),
            ("c", "base"),
            ("c", "offset"),
            ("c", "united"),
            ("c", "c"),
        ):
            for name in FORMULAS:
                print(
                    tool,
                    name,
                    a,
                    b,
                    *[
                        f"{100 * (ratio(groups[name, tool, o, a, b]) - 1):+.2f}"
                        for o in ("random", "grouped", "short")
                    ],
                )
        for mode in ("offset", "choose", "flag", "united"):
            print(tool, mode, verdict(groups, tool, mode))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report(experiment().replay(HERE / "transfer"))
