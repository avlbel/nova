"""Fault ordering and partial writes across protected pages, including the first missing slot."""
import argparse
from array import array
from pathlib import Path
import tempfile

from loops import LOOPS, TASKS, Variant, WIDE, oracle
from versus_c.zed.fields_guard import ADAPTER, Fixed, MAX, PAGE, bc, exercise


def expected(task, xs, ys):
    for i, x in enumerate(xs):
        if task == "zero" and x == 0:
            return b"1:36: Nova trap: zero divisor\n"
        if task == "overflow" and x == MAX:
            return b"1:36: Nova trap: overflow\n"
        if i >= len(ys):
            line = dict(invoice=14, rgb=11, branch=9, zero=6, overflow=6)[task]
            return f"{line}:9: Nova trap: index out of range\n".encode()
        ys[i] = 70 // x if task == "zero" else x + 1 if task == "overflow" else oracle(task, x)
    return None


def vectors(task, observe=expected):
    good, bad = [], []
    for xs in ([], [MAX], [0], [1, MAX], [1, 0], [1, 5, MAX], [1, 5, 0],
               [1, 5, 3, 7], [2**32-1, 2**32, 2**32+1, 2**63], list(range(1, 513))):
        for size in (0, 1, 2, 3, 4, 511, 512):
            initial = [MAX - k for k in range(size)]
            ys = initial.copy()
            error = observe(task, xs, ys)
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
        for task in (*TASKS, "overflow", "zero"):
            cases = vectors(task)
            modes = LOOPS + (tuple(m + "32" for m in LOOPS) if task in WIDE else ())
            for mode in modes:
                unit = Variant(task, mode).generate()
                if task in ("invoice", "branch", "overflow") and mode in ("original", "both"):
                    assert unit == Fixed(task, mode).generate()
                src.write_text(unit + bc.ASSERTS)
                for opt in ([], ["-O3", "-march=haswell"]):
                    bc.build_c(cc, "-fPIE", *opt, "-Dfn_work=fn_transfer", "-c", src,
                               "-o", tmp / "transfer.o", san=san)
                    bc.build_c(cc, "-r", tmp / "adapter.o", tmp / "transfer.o", "-o", obj)
                    exercise(tmp, obj, cc, (cc, task, mode, bool(opt)), cases, san)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.sanitize)
