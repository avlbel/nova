"""A matched manual C control for stride, separate from the initial measurements."""

from functools import partial
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.padding import (
    Case,
    Study,
    HERE,
    Kernel,
    TASKS,
    expected,
    reference,
    text,
    vectors,
    verify,
)

SEED = 191272


def suite():
    task = "stride"
    d, hi = TASKS[task]
    kernels = {
        "c_full": Kernel(reference(task, "c", "32768 + (x / 24) * 24"), "c_full"),
        "c": Kernel(reference(task, "c", "32768 + (x % 32768 / 24) * 24"), "c"),
        "nova_input": Kernel(text(d, hi, "input"), "nova_input"),
    }
    samples = {
        order: (xs, [expected(d, x) for x in xs], 2048)
        for order, xs in vectors(Random(SEED), d, hi).items()
    }
    pairs = (("c_full", "c"), ("c", "c"), ("c", "nova_input"))
    case = Case(kernels, samples, pairs, partial(verify, d, hi))
    return Study({task: case}, SEED, 30)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    suite().cli(HERE / "control")
