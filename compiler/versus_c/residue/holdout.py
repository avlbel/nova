"""Evaluate the frozen compiler-dependent policy on a new array and one new formula."""

from dataclasses import replace
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trials.weave import measure as weave
from versus_c.residue import cycle, transfer
from versus_c.residue.kernels import HERE
from versus_c.residue.series import Case, Study
from versus_c.residue.verdict import benefit, ratio

POLICY = {"gcc": "shift_joint", "clang": "united"}
PAIRS = (
    ("base", "united"),
    ("base", "shift_joint"),
    ("base", "offset"),
    ("c", "c"),
    ("c", "base"),
    ("c", "united"),
    ("c", "shift_joint"),
)


def experiment():
    rng = Random(191237)
    xs = [rng.getrandbits(32) for _ in range(262144)]
    apps, _ = weave.final_programs()
    cases = {}
    formulas = {name: transfer.FORMULAS[name] for name in ("B", "half", "high")}
    formulas["fresh"] = transfer.Formula(13, 6, 181, 103, 193, 32)
    for name, f in formulas.items():
        modes = transfer.kernels(name, f, apps)
        selected = {k: modes[k] for k in ("base", "offset", "united", "c")}
        selected["shift_joint"] = replace(modes["base"], mode="shift_joint")
        data = {"words": (xs, list(map(f.compute, xs)), 96)}
        cases[name] = Case(selected, data, PAIRS, f.verify)
    return Study(cases, 191238, 24, cycle.large_driver())


def policy(study, groups):
    for name in study.cases:
        for tool, mode in POLICY.items():
            original = groups[name, tool, "words", "base", mode]
            manual = groups[name, tool, "words", "c", mode]
            peak = max(r[4] for r in original + manual)
            good = benefit(original)
            qualified = ratio(manual) <= 1.10 and peak <= 32768
            yield name, tool, mode, good, qualified, peak, good and qualified


if __name__ == "__main__":
    study = experiment()
    study.cli(HERE / "holdout")
    if len(sys.argv) == 1:
        checks = list(policy(study, study.replay(HERE / "holdout")))
        print("case tool mode benefit qualified peak_KiB passed")
        for record in checks:
            print(*record)
        print("fixed policy passed", all(r[-1] for r in checks))
