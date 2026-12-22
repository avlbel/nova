"""The interval search must work at the window boundary and on unresolved cuts."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from digit_cases import samples
from digit_check import audit, test
from interval_sum import VARIANTS, WINDOW, emit


def extended(minimum):
    yield from samples(minimum)
    if minimum <= WINDOW:
        return
    for n in (
        WINDOW - 1,
        WINDOW,
        WINDOW + 1,
        WINDOW + 2,
        WINDOW + 3,
        2 * WINDOW + 7,
        8193,
    ):
        for first in (-11, 11):
            yield [(n - i, first if i == 0 else (1 if i % 2 else -1)) for i in range(n)]
            yield [(n - i, first if i == 0 else 0) for i in range(n)]
            yield [
                (n - i, first * (minimum // 100) if i % 3 else first) for i in range(n)
            ]
            yield [(int(i == 0), first) for i in range(n)]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    audit(VARIANTS, emit)
    with TemporaryDirectory() as work:
        test(Path(work), args.sanitize, VARIANTS, emit, extended)
