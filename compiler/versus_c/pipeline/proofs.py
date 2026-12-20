"""Paired effects of a dependent bound and an explicit field annotation."""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.call_range.width import WordCompiler
from versus_c.pipeline.entry import Annotated, Force, ForceNarrow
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
from versus_c.pipeline.partition import SplitCompiler


class ForceSplit(Annotated, SplitCompiler):
    policy = "force"


class ForceWord(Annotated, WordCompiler):
    policy = "force"


def annotate_stock(text):
    assert text.count("value: usize") == 1
    return text.replace("value: usize", "value: int[0..12285]")


def typed(task):
    return annotate_stock(source(task)) if task == "stock" else source(task)


VARIANTS = {
    "base": Compiler,
    "force": Force,
    "word": ForceWord,
    "force32": ForceNarrow,
    "proof": ForceSplit,
}


class Program(Kernel):
    def generate(self):
        return VARIANTS[self.mode](self.text).build(True) + BRIDGE


def suite():
    cases = {}
    for task in TASKS:
        apps = {
            "c": Kernel(manual(task), "c"),
            "staged": Kernel(manual(task, staged=True), "staged"),
            "base": Program(source(task), "base"),
            "force32": Program(source(task), "force32"),
            "proof": Program(typed(task), "proof"),
        }
        pairs = (
            ("c", "c"),
            ("c", "force32"),
            ("c", "proof"),
            ("staged", "proof"),
            ("base", "proof"),
            ("force32", "proof"),
        )
        if task == "stock":
            apps["force"] = Program(typed(task), "force")
            apps["word"] = Program(typed(task), "word")
            pairs += (("force32", "force"), ("force", "word"), ("word", "proof"))
        cases[task] = Case(apps, samples(task, 201209, 4096), pairs, partial(verify, task))
    return Study(cases, 201209, 48)


if __name__ == "__main__":
    if "--validate" in sys.argv:
        from versus_c.pipeline.validate import cli

        sys.argv.remove("--validate")
        cli(VARIANTS, typed)
    else:
        suite().cli(HERE / "proofs")
