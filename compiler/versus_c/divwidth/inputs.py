"""Frozen domain, models independent from emitted C and all paired variants."""
from functools import lru_cache
from itertools import product
from random import Random
import runpy

from prepare import HERE

ROOT = HERE.parents[1]
PROGRAMS = {
    "world": "generalization/world.nova",
    "pool": "queue/control/queue.nova",
    "array": "queue/solutions/nova1/queue.nova",
    "legacy": "queue/base/queue.nova",
}
WRAP = {"world": "world", "pool": "queue", "array": "queue"}
WORLD = runpy.run_path(str(ROOT/"generalization/oracle.py"))["model"]
QUEUE = runpy.run_path(str(ROOT/"queue/oracle.py"))["model"]
GRID = tuple(product((0, 1, 8, 128, 4096, 65536), (42,), (2, 7, 128, 130, 1021)))
ZERO = (0, 42, 0)
MAX = 2**64-1


@lru_cache(None)
def expected(task, n, seed, width):
    if task == "world":
        return WORLD("world", n, seed, width)
    if task in ("queue", "pool", "array", "legacy"):
        return QUEUE(n, seed, width, legacy=task=="legacy")
    raise ValueError(task)


def cases():
    yield from GRID
    yield from product(range(65), (0, 1, 7, 42, 191, 2147483646), (1, 2, 3, 8, 31))
    rng = Random(702)
    for _ in range(400):
        yield rng.randrange(5000), rng.randrange(2147483647), rng.randrange(1, 1025)
