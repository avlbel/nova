"""An isolated C inlining experiment at a selected exported definition."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.call_range.width import NarrowCompiler
from versus_c.pipeline.measure import (
    BRIDGE,
    Case,
    Study,
    HERE,
    TASKS,
    Kernel,
    source,
    manual,
    verify,
    samples,
)

ATTRIBUTES = {
    "force": "extern inline __attribute__((always_inline)) ",
    "prevent": "__attribute__((noinline)) ",
}


def annotate(code, definition, policy):
    if code.count(definition) != 1:
        raise ValueError("ambiguous or missing definition")
    return code.replace(definition, ATTRIBUTES[policy] + definition)


class Annotated:
    policy = None

    def build(self, library):
        code = super().build(library)
        return annotate(code, self.done["run"], self.policy)


class Force(Annotated, Compiler):
    policy = "force"


class Prevent(Annotated, Compiler):
    policy = "prevent"


class ForceNarrow(Annotated, NarrowCompiler):
    policy = "force"


class PreventNarrow(Annotated, NarrowCompiler):
    policy = "prevent"


VARIANTS = {
    "base": Compiler,
    "force": Force,
    "prevent": Prevent,
    "narrow": NarrowCompiler,
    "force32": ForceNarrow,
    "prevent32": PreventNarrow,
}


class Entry(Kernel):
    def generate(self):
        return VARIANTS[self.mode](self.text).build(True) + BRIDGE


def suite():
    cases = {}
    for task in TASKS:
        apps = {
            "c": Kernel(manual(task), "c"),
            **{mode: Entry(source(task), mode) for mode in VARIANTS},
        }
        pairs = (
            ("c", "c"),
            ("c", "narrow"),
            ("c", "prevent32"),
            ("c", "force32"),
            ("base", "force"),
            ("prevent", "force"),
            ("narrow", "force32"),
            ("prevent32", "force32"),
            ("force", "force32"),
        )
        cases[task] = Case(apps, samples(task, 201205, 4096), pairs, partial(verify, task))
    return Study(cases, 201205, 60)


if __name__ == "__main__":
    if "--validate" in sys.argv:
        from versus_c.pipeline.validate import cli

        sys.argv.remove("--validate")
        cli(VARIANTS)
    else:
        suite().cli(HERE / "entry")
