"""Instrument the staged owner kit, then repeat front-end and boundary checks."""

from argparse import ArgumentParser
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from array_limits import exercise
import array_san
from loan_front import audit


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("sources", type=Path, help="staged bootstrap directory")
    args.add_argument("old", type=Path)
    args.add_argument("new", type=Path)
    args.add_argument("--cc", choices=("gcc", "clang"), required=True)
    args.add_argument("--split", action="store_true")
    options = args.parse_args()
    os.environ.update(ASAN_OPTIONS="detect_leaks=1:halt_on_error=1", UBSAN_OPTIONS="halt_on_error=1")
    with TemporaryDirectory() as work:
        root = Path(work)
        kit = root / "instrumented"
        with patch.object(array_san, "HERE", options.sources.resolve()):
            array_san.compile_kit(kit, options.new.resolve(), "owner-" + options.cc, options.split)
        exercise(kit)
        audit(options.old.resolve(), kit, root, True)
        print("owner", options.cc, "split", options.split, "instrumented commands", 3, "leaks on")
