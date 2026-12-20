"""An untouched suffix and the cost of adding its guard on a full call."""

from functools import partial
from pathlib import Path
from random import Random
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
    source,
)
from versus_c.records.controls import wide, verdict, inspect, measure, band
from versus_c.records.domain import TASKS, SIZES, record, views
from versus_c.records.fieldpass import Carry
from versus_c.records.prefixpass import Prefix
from versus_c.records.validate import cases, cli as validate

MODES = {"base": COMPILERS["base"], "carry": Carry, "prefix": Prefix}


def mixed(task, changed, top):
    yield from cases(task, changed, top)
    if task != "page":
        return
    rng = Random(201238)
    for n in (1, 2, 7, 17, 257):
        rows = [tuple(rng.randint(0, top) for _ in range(3)) for _ in range(n)]
        initial = [rng.randint(0, top) for _ in range(3 * n + 4)]
        initial[n - 1] = top
        for used in sorted({0, 1, n // 2, n - 1, n}):
            values = [record(task, row)[0] for row in rows[:used]] + initial[used:n]
            expected = values + [
                views(task, (v,), changed)[side] for side in range(2) for v in values
            ]
            expected += [n] + initial[-3:]
            for y, z in sorted({(used, n), (n, used), (used, used), (n, n)}):
                yield "P", rows, (used, y, z, n, n, n), initial, expected, ""


def suite():
    configs = {}
    for changed in (False, True):
        for task in ("page", "partial", "raster") if changed else ("page", "partial"):
            peers = PEERS if changed else ()
            apps = kernels(task, changed, MODES, peers)
            apps["wide"] = wide(task, changed)
            pairs = (
                ("c", "c"),
                ("c", "prefix"),
                ("wide", "prefix"),
                ("base", "prefix"),
                ("carry", "prefix"),
            )
            pairs += tuple(("c", k) for k in peers)
            key = task + ("_edit" if changed else "")
            configs[key] = Case(
                apps,
                samples(task, changed, 201235 + changed),
                pairs,
                partial(verify, task, changed),
            )
    return Study(configs, 201235, 32)


def compare(study, root):
    verdict(study, root, ("prefix",), verbose="--details" in sys.argv, previous="carry")
    groups = study.replay(root)
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES:
                gain, sub, _ = measure(groups, case, tool, n, "carry", "prefix")
                print(
                    "change",
                    case,
                    tool,
                    n,
                    band(gain),
                    band(sub),
                    "regression",
                    max(gain) > 1.1,
                    "gain",
                    max(gain) <= 0.8 and max(sub) < 1,
                )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "prefix"
    if "--verdict" in sys.argv:
        compare(suite(), root)
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None, skip=PEERS)
    elif "--validate" in sys.argv:
        sys.argv.remove("--validate")
        validate(MODES, ("page", "raster"), mixed)
    elif "--cost" in sys.argv:
        from versus_c.records.cost import cli as cost

        sys.argv.remove("--cost")
        cost(
            "prefix_cost", {"carry": Carry, "prefix": Prefix}, 201237, {t: source(t) for t in TASKS}
        )
    else:
        suite().cli(root)
