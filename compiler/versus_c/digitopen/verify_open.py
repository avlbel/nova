"""Differential checks against the stock window, the source model and a Nova caller."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import open_scan
import open_delta
import correctness as prior
import caller


def verify(work, static):
    with patch.multiple(prior, candidate=open_scan, MODES=("window", "defer"),
                        check_scan=open_delta.check_scan):
        prior.static()
        if static:
            return
        for san in (False, True):
            for cc in ("gcc", "clang"):
                prior.radix(work, cc, san)
            prior.d130(work, san)


if __name__ == "__main__":
    p = ArgumentParser()
    action = p.add_mutually_exclusive_group()
    action.add_argument("--static", action="store_true")
    action.add_argument("--caller", action="store_true")
    action.add_argument("--caller-static", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        if args.caller or args.caller_static:
            with patch.multiple(caller, local_scan=open_scan, check_scan=open_delta.check_scan):
                if args.caller_static:
                    for task in "ST":
                        bases = caller.judge.BASES[task]
                        src = caller.program(task, bases)
                        modes = [name for name, _ in caller.variants(src, bases)]
                        assert modes == ["opt", "window", "local", "defer"]
                else:
                    caller.run(Path(work), objdump=True)
        else:
            verify(Path(work), args.static)
