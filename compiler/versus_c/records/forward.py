"""Reuse the full-width load without substituting a narrowed argument."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.extent import (
    Dynamic,
    Study,
    Case,
    HERE,
    TAGS,
    DRIVER_BYTES,
    samples,
    verify,
    suite as extent,
    match,
    measure,
    band,
    verdict,
    source,
)
from versus_c.records.prefixpass import Prefix, Forward
from versus_c.records.prefix import MODES, TASKS, validate, mixed

KEYS = tuple(f"8191-{t}" for t in TAGS)
REFS = ("c", "wide", "base", "carry", "prefix")


def suite():
    cases = {}
    for changed, (name, case) in enumerate(extent().cases.items()):
        apps = dict(case.kernels)
        apps["forward"] = Dynamic(source("page", changed), "forward", "page", Forward)
        pairs = (("c", "c"),) + tuple((a, "forward") for a in REFS)
        cases[name] = Case(apps, samples(changed, (8191,), 201241), pairs, partial(verify, changed))
    return Study(cases, 201241, 24, DRIVER_BYTES)


def compare(study, root):
    verdict(
        study, root, ("forward",), sizes=KEYS, verbose="--details" in sys.argv, previous="carry"
    )
    groups = study.replay(root)
    for n in KEYS:
        passes = []
        for case in study.cases:
            for tool in ("gcc", "clang"):

                def check(a):
                    return measure(groups, case, tool, n, a, "forward")

                good = all(max(q) <= 1.1 and mem <= 32768 for q, _, mem in map(check, REFS))
                passes.append(good)
                gain, sub, _ = check("prefix")
                print(
                    "change",
                    case,
                    tool,
                    n,
                    good,
                    band(gain),
                    band(sub),
                    "gain",
                    max(gain) <= 0.8 and max(sub) < 1,
                )
        print("all", n, sum(passes), all(passes))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "forward"
    if "--verdict" in sys.argv:
        compare(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    elif "--validate" in sys.argv:
        sys.argv.remove("--validate")
        validate(
            {"base": MODES["base"], "prefix": Prefix, "forward": Forward}, ("page", "raster"), mixed
        )
    elif "--cost" in sys.argv:
        from versus_c.records.cost import cli as cost

        sys.argv.remove("--cost")
        cost(
            "forward_cost",
            {"prefix": Prefix, "forward": Forward},
            201243,
            {t: source(t) for t in TASKS},
        )
    else:
        suite().cli(root)
