"""Separate full-word projection schedules after the same safety proof."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.records.prefixpass import Forward
from versus_c.records.extent import (
    Case,
    Study,
    HERE,
    Dynamic,
    DRIVER_BYTES,
    samples,
    verify,
    match,
    TAGS,
    measure,
    band,
)
from versus_c.records.forward import suite as previous
from versus_c.records.prefix import validate, mixed, source
from versus_c.records.small import SIZES as SMALL

SEED = 201248
SIZES = {n: SMALL.get(n, SMALL[1024]) for n in (257, 1023, 1024, 1025, 4093)}
CHAIN = ("three", "two", "shared", "direct", "word", "forward")
PAIRS = (
    ("c", "c"),
    ("forward", "forward"),
    ("c", "forward"),
    ("wide", "forward"),
    ("carry", "three"),
    ("carry", "forward"),
    ("prefix", "forward"),
) + tuple(zip(CHAIN, CHAIN[1:]))


class Word(Forward):
    width = "size_t"


class Direct(Forward):
    passes = 1

    def checked_function(self, k, params, ret, body):
        start, used = len(self.inlined), len(self.uses)
        f = super().checked_function(k, params, ret, body)
        plan = self.plans.get(k, {})
        if plan.get("suffix"):
            # Once has proved the prefix bounds, but the diagnostic variant
            # emitted original calls. Report only uses that actually survived.
            del self.inlined[start:]
            del self.uses[used:]
            plan.update(
                passes=self.passes, control=type(self).__name__, suffix=self.passes == 1
            )
        return f

    def schedule(self, f, fallback, body, first, second, store):
        return super().schedule(fallback, fallback, body, first, second, store)


class Shared(Direct):
    passes = 2

    def schedule(self, f, fallback, body, first, second, store):
        old = fallback.lines

        def span(row):
            return fallback.statement_lines[id(row)]

        # Keep the whole supplier and the reset of the induction variable.
        # The proof for all words also covers the newly generated prefix.
        begin = span(body[1])[0]
        cut = span(first)[1]
        end = span(body[3])[1]
        return old[begin:cut] + self.suffix_view(fallback, first, second) + old[cut:end]


class Two(Shared):
    def suffix_view(self, original, first, second):
        a, b = original.statement_lines[id(second)]
        return original.lines[a:b]


class Three(Direct):
    passes = 3

    def schedule(self, f, fallback, body, first, second, store):
        a = fallback.statement_lines[id(body[1])][0]
        b = fallback.statement_lines[id(body[5])][1]
        return fallback.lines[a:b]


MODES = {"three": Three, "two": Two, "shared": Shared, "direct": Direct, "word": Word}


def suite():
    cases = {}
    for changed, (name, case) in enumerate(previous().cases.items()):
        apps = {k: v for k, v in case.kernels.items() if k != "base"}
        for k, cls in MODES.items():
            apps[k] = Dynamic(source("page", changed), k, "page", cls)
        data = samples(changed, [1024] if changed else SIZES, SEED, sizes=SIZES)
        cases[name] = Case(apps, data, PAIRS, partial(verify, changed))
    return Study(cases, SEED, 32, DRIVER_BYTES)


def report(study, root):
    groups = study.replay(root)
    controls = []
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(row[3:]) for g in groups.values() for row in g),
    )
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES if case == "page" else [1024]:
                for tag in TAGS:
                    key = f"{n}-{tag}"
                    out = []
                    stable = []
                    noisy = False
                    for a, b in PAIRS:
                        q, sub, mem = measure(groups, case, tool, key, a, b)
                        out.append(f"{a}/{b} " + band(q))
                        if a == b:
                            controls.extend(q)
                            noisy |= min(q) < 0.90 or max(q) > 1.10
                        elif min(q) >= 1.10 and min(sub) > 1.0:
                            stable.append(f"{a}/{b}")
                        if "--details" in sys.argv:
                            print(
                                "pair", case, tool, key, a, b, band(q), band(sub), mem
                            )
                    print(
                        "result",
                        case,
                        tool,
                        key,
                        "noisy" if noisy else "ok",
                        ",".join(stable) or "-",
                        *out,
                    )
    print("self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "factors"
    if "--verdict" in sys.argv:
        report(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    elif "--validate" in sys.argv:
        sys.argv.remove("--validate")
        validate({"base": Compiler, **MODES}, ("page", "raster"), mixed)
    else:
        suite().cli(root)
