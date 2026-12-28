"""Re-use each independent model with a *pair* of implementations at a time."""
from argparse import ArgumentParser
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import local_scan
import check_prefix
import correctness as previous


def check_scan(old, new, *, mode):
    if mode == "mask":
        return check_mask(old, new)
    return check_prefix.check_scan(old, new, mode=mode)


check_mask = previous.check_scan


def experiment(mode):
    return patch.multiple(previous, candidate=local_scan, MODES=("window", mode),
                          check_scan=partial(check_scan, mode=mode))


def verify(mode, static):
    print("window vs", mode, flush=True)
    with experiment(mode):
        previous.static()
        if static:
            return
        with TemporaryDirectory() as work:
            for san in (False, True):
                for cc in ("gcc", "clang"):
                    previous.radix(Path(work), cc, san)
                previous.d130(Path(work), san)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--static", action="store_true")
    p.add_argument("--mode", choices=local_scan.MODES[1:])
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for mode in ([args.mode] if args.mode else local_scan.MODES[1:]):
        verify(mode, args.static)
