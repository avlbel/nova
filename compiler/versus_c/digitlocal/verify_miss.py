"""Check the alternative against the standard window and both arithmetic models."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import miss_scan
import correctness as previous


def verify(static):
    with patch.multiple(previous, candidate=miss_scan, MODES=("window", "miss"),
                        check_scan=miss_scan.check_scan):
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
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    verify(args.static)
