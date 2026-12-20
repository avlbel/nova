"""Compare compiler-generated helpers with known disjoint hand-written calls."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.bench import (
    Case,
    Study,
    HERE,
    SIZES,
    COMPILERS,
    kernels,
    samples,
    verify,
    source,
)
from versus_c.records.boundary import suite as controls, metadata
from versus_c.records.columns import remarks
from versus_c.records.controls import verdict, inspect, measure, band
from versus_c.records.domain import TASKS
from versus_c.records.fieldpass import Carry
from versus_c.records.privatepass import Private, Shared, Inline

MODES = {
    **COMPILERS,
    "carry": Carry,
    "private": Private,
    "shared": Shared,
    "inline": Inline,
}
REFS = ("c", "wide", "csplit", "cout", "base", "once", "carry")
TASK = "telemetry"


def suite():
    cases = {}
    previous = controls().cases
    for changed in (False, True):
        key = TASK + ("_edit" if changed else "")
        apps = kernels(TASK, changed, MODES, ())
        for name in ("wide", "csplit", "cout", "separate", "wsplit", "wout"):
            apps[name] = previous[key].kernels[name]
        pairs = (("c", "c"),) + tuple(
            (a, "private")
            for a in (*REFS, "wsplit", "wout", "separate", "shared", "inline")
        )
        cases[key] = Case(
            apps,
            samples(TASK, changed, 201232 + changed),
            pairs,
            partial(verify, TASK, changed),
        )
    return Study(cases, 201232, 40)


def compare(study, root):
    verdict(study, root, ("private",), verbose="--details" in sys.argv, previous="once")
    groups = study.replay(root)
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES:

                def check(a):
                    return measure(groups, case, tool, n, a, "private")

                gain, sub, _ = check("carry")
                ok = all(
                    max(q) <= 1.1 and mem <= 32768 for q, _, mem in map(check, REFS)
                )
                print(
                    "full",
                    case,
                    tool,
                    n,
                    ok,
                    "vs split",
                    *(band(check(k)[0]) for k in ("csplit", "cout", "wsplit", "wout")),
                    "separate",
                    band(check("separate")[0]),
                    "shared",
                    band(check("shared")[0]),
                    "inline",
                    band(check("inline")[0]),
                    "carry",
                    band(gain),
                    band(sub),
                    "gain",
                    max(gain) <= 0.8 and max(sub) < 1,
                )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "private"
    if "--verdict" in sys.argv:
        compare(suite(), root)
    elif "--remarks" in sys.argv:
        remarks(suite())
    elif "--ir" in sys.argv:
        metadata(suite())
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None)
    elif "--validate" in sys.argv:
        from versus_c.records.validate import cli as validate

        sys.argv.remove("--validate")
        validate(MODES, (TASK,))
    elif "--cost" in sys.argv:
        from versus_c.records.cost import cli as cost

        sys.argv.remove("--cost")
        cost(
            "private_cost",
            {"carry": Carry, "private": Private},
            201234,
            {t: source(t) for t in TASKS},
        )
    else:
        suite().cli(root)
