"""Unequal capacities, partial writes and two possible traps at one index."""

import argparse
from array import array
from pathlib import Path
import tempfile

from fields import Fixed, MODES, TASKS, model
from pair_check import bc, exercise, PAGE, MAX

ADAPTER = """
#include "array_abi.h"
typedef Array_0_usize A;
extern size_t fn_transfer(A *, A *);
size_t fn_work(A *src, size_t op, A *dst, size_t i, size_t j) {
    return fn_transfer(src, dst);
}
"""


def oracle(task, xs, ys):
    for i, x in enumerate(xs):
        if task == "overflow" and x == MAX:
            return b"1:36: Nova trap: overflow\n"
        if i >= len(ys):
            line = {"invoice": 14, "branch": 9, "overflow": 6}[task]
            return f"{line}:9: Nova trap: index out of range\n".encode()
        ys[i] = x + 1 if task == "overflow" else model(task, x)
    return None


def vectors(task):
    good, bad = [], []
    for xs in ([], [MAX], [0], [1, MAX], [77, 42, MAX], [0, 3, 5, 6], list(range(512))):
        for size in (0, 1, 2, 3, 4, 511, 512):
            initial = [MAX - k for k in range(size)]
            ys = initial.copy()
            error = oracle(task, xs, ys)
            payload = array("Q", ys).tobytes()
            for left in range(2 if xs else 3):
                for right in range(2 if size else 3):
                    raw = array("Q", [0, 0, 0, left, right, len(xs), size, *xs, *initial]).tobytes()
                    page = (payload.rjust if right == 1 else payload.ljust)(PAGE, b"\xa5")
                    if error:
                        bad.append((raw, error, page))
                    else:
                        good.append((raw, array("Q", [len(xs)]).tobytes() + page))
    return good, bad


def run(tmp, san):
    adapter = tmp / "adapter.c"
    adapter.write_text(ADAPTER)
    src, obj = tmp / "unit.c", tmp / "unit.o"
    for cc in ("gcc", "clang"):
        bc.build_c(cc, "-fPIE", "-c", adapter, "-o", tmp / "adapter.o")
        for task in (*TASKS, "overflow"):
            cases = vectors(task)
            for mode in MODES[1:]:
                src.write_text(Fixed(task, mode).generate() + bc.ASSERTS)
                bc.build_c(cc, "-fPIE", "-Dfn_work=fn_transfer", "-c", src,
                           "-o", tmp / "transfer.o", san=san)
                bc.build_c(cc, "-r", tmp / "adapter.o", tmp / "transfer.o", "-o", obj)
                exercise(tmp, obj, cc, (cc, task, mode), cases, san)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.sanitize)
