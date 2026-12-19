"""A post-hoc selector. Preserve every original assignment in a checked addition tree."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nova01 import Compiler
from versus_c.slices.lower import Arithmetic, Experiment, binary
from versus_c.slices.measure import HIGH, suite
from versus_c.slices.price import attempt, bundles
from versus_c.slices.transfer import TASKS, source


class CheckedSums(Arithmetic):
    def __init__(self, *args):
        super().__init__(*args)
        self.undo = []

    def replace(self, line, value):
        self.undo.append((len(self.lines) - 1, self.lines[-1]))
        super().replace(line, value)

    def binary(self, node, want):
        if not binary(node, "+"):
            return super().binary(node, want)
        first = len(self.undo)
        sites = len(self.arithmetic_sites)
        result = super().binary(node, want)
        if len(self.arithmetic_sites) != sites:
            while len(self.undo) > first:
                index, original = self.undo.pop()
                self.lines[index] = original
                self.comp.joins.pop()
        return result


class Select(Experiment):
    worker = CheckedSums


def check(text, expect):
    base = attempt(Compiler, text)
    mask = attempt(Experiment, text)
    chosen = attempt(Select, text)
    assert base[1] == mask[1] == chosen[1]
    assert chosen == (mask if expect else base)
    assert bool(chosen[2]) == expect
    return chosen[2]


def verify():
    corpus = bundles()["corpus"]
    for text in corpus.values():
        check(text, False)
    print("unchanged corpus", len(corpus))
    for name, case in suite().cases.items():
        print(name, check(case.kernels["mask"].text, name not in HIGH))
    for task in TASKS:
        print(task, check(source(task, "mask"), task != "tag"))


if __name__ == "__main__":
    verify()
