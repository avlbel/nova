"""Paired medians and the complete gates, with reproducible schedule and inputs."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.pipeline import proofs
from versus_c.pipeline.inputs import HERE, ORDERS
from versus_c.pipeline.report import load, band, ratios, gate, costs


def report(study, root, baseline, target, threshold, controls=()):
    groups = load(study, root)
    for task, case in study.cases.items():
        for tool in ("gcc", "clang"):
            for a, b in case.pairs:
                values = [ratios(groups[task, tool, o, a, b]) for o in ORDERS]
                overall = [v[0] for v in values]
                splits = [r for v in values for r in v[1:]]
                print(task, tool, a, b, band(overall), band(splits))
                if (a, b) == (baseline, target):
                    if task in controls or tool in controls:
                        print("no regression", max(overall) <= 1.10)
                    else:
                        print("gain", max(overall) <= threshold and max(splits) < 1)
            passed = gate(groups, task, tool, target)
            print(task, tool, "C memory base", *passed, "passed", all(passed))
            print(
                "distinct us",
                {
                    b: round(costs(study, groups, task, tool, b)[ORDERS.index("distinct")], 3)
                    for a, b in case.pairs
                    if a == "c"
                },
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report(proofs.suite(), HERE / "proofs", "force32", "proof", 0.80)
