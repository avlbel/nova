"""Instrument the isolated checker and emitter, including their series driver."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import array_san
from receiver_audit import audit, samples
from receiver_boundary import check_limits
from receiver_forward import audit as forward
from receiver_stage import HERE, stage


def run(old, new, tag, split):
    os.environ.update(ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1")
    recorded = json.loads((HERE / "receiver-path/result.json").read_text())
    with TemporaryDirectory() as work:
        root = Path(work)
        staged = stage(root / "private")
        kit = root / "instrumented"
        with patch.object(array_san, "HERE", staged):
            array_san.compile_kit(kit, new, tag, split)
        array_san.exercise(kit)
        forward(old, kit, False)
        check_limits(old, kit)
        for name, rows in samples():
            if name == "search":
                continue
            result = audit(name, rows, old, kit, root)
            assert result == recorded[name]
        print("verified", tag, "split", split, "mixed, independent, limits, order")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("tag", choices=array_san.TAGS)
    p.add_argument("--split", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    suffix = "-e1c1p0" if args.split else ""
    run(args.old.resolve() / args.tag, args.new.resolve() / (args.tag + suffix),
        args.tag, args.split)
