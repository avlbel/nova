"""An out-of-contract result takes precedence over an invalid destination."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.pipeline.proofs import typed, ForceSplit
from versus_c.pipeline.validate import cli


def damaged(task):
    if task == "blend":
        return typed(task).replace("b * w", "b * (w + 1)")
    assert task == "stock"
    return typed(task).replace("12285", "12284")


def cases(task, top):
    site, high = (20, 65535) if task == "blend" else (17, 12284)
    error = f"{site}:35: Nova trap: range int[0..{high}]"
    index = f"{site}:9: Nova trap: index out of range"
    for size in (1, 2, 8, 17, 257):
        rows = [(0, 0, 0)] * (size - 1) + [(top, top, top)]
        prefix = dict.fromkeys(range(size - 1), 0)
        yield "P", rows, (size, size, size), prefix, error
        yield "P", rows, (size - 1, 0, 0), prefix, error
        if size > 1:
            yield "P", rows, (0, 0, 0), {}, index


if __name__ == "__main__":
    cli(
        {"base": Compiler, "proof": ForceSplit},
        damaged,
        cases=cases,
        tasks=("blend", "stock"),
    )
