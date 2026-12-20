"""What remains after omitting either or both independent output loops?"""

from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.pipeline.measure import (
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

STAGES = ("supply", "left", "right", "both")
SEED = 201203


def program(task, stages):
    src = source(task)
    if stages not in STAGES:
        raise ValueError(stages)
    reset = "\n    i = 0\n"
    body, first, second = src.split(reset)
    tail = "    return i\n}\n"
    assert second.endswith(tail) and "left[i]" in first and "right[i]" in second
    if stages in ("left", "both"):
        body += reset + first
    if stages in ("right", "both"):
        body += reset + second[: -len(tail)]
    return body + tail


def suite():
    cases = {}
    for task in TASKS:
        for stage in STAGES:
            text = program(task, stage)
            if stage == "both":
                assert text == source(task)
            kernels = {
                "c": Kernel(manual(task, stages=stage), "c"),
                "staged": Kernel(manual(task, staged=True, stages=stage), "staged"),
                "base": Kernel(text, "base"),
                "narrow": Kernel(text, "narrow"),
            }
            pairs = tuple(("c", k) for k in kernels) + (("base", "narrow"),)
            cases[task + "_" + stage] = Case(
                kernels,
                samples(task, SEED, 2048, stage),
                pairs,
                partial(verify, task, stages=stage),
            )
    return Study(cases, SEED, 40)


if __name__ == "__main__":
    suite().cli(HERE / "stages")
