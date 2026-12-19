"""Paired effects and within-round sensitivity to the period of the input."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from versus_c.residue.cycle import experiment
from versus_c.residue.kernels import HERE, TOOLCHAINS
from versus_c.residue.verdict import benefit, ratio


def contrast(repeat, varied):
    # y/x within each adjacent pair, then compare the two orders from the same
    # round. The orders themselves need not be adjacent.
    changes = [(v[1] / v[0]) / (r[1] / r[0]) for r, v in zip(repeat, varied, strict=True)]
    half = len(changes) // 2
    return median(changes), median(changes[:half]), median(changes[half:])


def report(study, groups):
    print("tool workload baseline candidate repeat varied change halves (%)")
    for tool in TOOLCHAINS:
        wins = []
        for name, case in study.cases.items():
            for a, b in case.pairs:
                rows = [groups[name, tool, o, a, b] for o in ("repeat", "varied")]
                effects = contrast(*rows)
                print(
                    tool,
                    name,
                    a,
                    b,
                    *[f"{100 * (v - 1):+.2f}" for v in (ratio(rows[0]), ratio(rows[1]), *effects)],
                )
                if a == "base" and b == "shift" and all(benefit(r) for r in rows):
                    wins.append(name)
                if a == "c" and b == "shift_joint":
                    print(
                        "110% C and 32 MiB",
                        all(ratio(r) <= 1.1 and max(x[4] for x in r) <= 32768 for r in rows),
                    )
        print(tool, "shift benefit", wins, "passed", len(wins) == len(study.cases))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    study = experiment()
    report(study, study.replay(HERE / "cycle"))
