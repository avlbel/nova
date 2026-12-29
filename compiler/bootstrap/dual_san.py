"""Instrument the checker and emitter of the private --array-shrink build."""
from argparse import ArgumentParser
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import array_san
from dual_check import checks, cases, controls, evaluate, invocation
from dual_stage import stage


def run(old, new, tag, split, installed=False):
    os.environ.update(ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1")
    rows = [*cases(), *controls()]
    with TemporaryDirectory() as work:
        root = Path(work)
        kit = root / "instrumented"
        source = array_san.HERE if installed else stage(root/"private")
        with patch.object(array_san, "HERE", source):
            array_san.compile_kit(kit, new, tag, split)
        array_san.exercise(kit)
        before, after = [checks(path, rows, root) for path in (old, kit)]
        _, stats = evaluate(rows, zip(before, after, strict=True))
        moved = 0
        for (_, _, raw, _), left, right in zip(rows, before, after, strict=True):
            if left != right:
                assert invocation(kit/"emit", raw) == (2, b"", right)
                assert invocation(kit/"check", raw) == (2, b"", right)
                moved += 1
            if left == b"0\n":
                assert invocation(kit/"emit", raw) == invocation(old/"emit", raw)
        assert moved == sum(stats["moves"].values())
        print(tag, "split", split, "checked", len(rows), "moves", moved,
              "accepted", stats["accepted"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("tag", choices=array_san.TAGS)
    p.add_argument("--split", action="store_true")
    p.add_argument("--installed", action="store_true", help="instrument the current B4 sources")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    suffix = "-e1c1p0" if args.split else ""
    run(args.old.resolve()/args.tag, args.new.resolve()/(args.tag+suffix),
        args.tag, args.split, args.installed)
