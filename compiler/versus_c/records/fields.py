"""Prespecified extension study, before and after the two changes."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.bench import (
    Case,
    Study,
    HERE,
    COMPILERS,
    PEERS,
    kernels,
    samples,
    verify,
)
from versus_c.records.controls import wide, verdict, inspect
from versus_c.records.domain import TASKS, source
from versus_c.records.fieldpass import Carry, Reload

TARGETS = ("fare", "telemetry")
MODES = {**COMPILERS, "reload": Reload, "carry": Carry}


def suite():
    cases = {}
    for changed in (False, True):
        for task in TARGETS:
            peers = PEERS if changed else ()
            apps = kernels(task, changed, MODES, peers)
            apps["wide"] = wide(task, changed)
            pairs = (
                ("c", "c"),
                ("c", "carry"),
                ("wide", "carry"),
                ("base", "carry"),
                ("once", "carry"),
                ("once", "reload"),
                ("reload", "carry"),
            )
            pairs += tuple(("c", k) for k in peers)
            key = task + "_edit" if changed else task
            cases[key] = Case(
                apps,
                samples(task, changed, 201224 + changed),
                pairs,
                partial(verify, task, changed),
            )
    return Study(cases, 201224, 40)


def cli():
    root = HERE / "fields"
    if "--validate" in sys.argv:
        from versus_c.records.validate import cli as validate

        sys.argv.remove("--validate")
        validate(MODES, TARGETS)
    elif "--verdict" in sys.argv:
        verdict(suite(), root, ("carry",), verbose="--details" in sys.argv, previous="once")
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None, skip=PEERS)
    elif "--cost" in sys.argv:
        from versus_c.records.cost import cli as cost

        sys.argv.remove("--cost")
        programs = {t: source(t) for t in TASKS}
        cost("field_cost", {k: MODES[k] for k in ("once", "carry")}, 201226, programs)
    else:
        suite().cli(root)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    cli()
