"""CLI comparison on all syntax errors and all trees without conditional bindings."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import tempfile

import audit_cli as cli
import bind_check
from bind_ref import Reference, Outside
import bind_samples
import bind_use
import host
import linear
import tree_audit
import tree_host
import verify as v


def extra():
    for index, s in enumerate(
        chain([bind_check.program()], bind_use.more(), bind_samples.directed())
    ):
        for mode in cli.COMMANDS:
            for diag in (0, 1):
                yield ("B4", index, -1), s.encode(), mode, diag


def supported(data):
    try:
        Reference(data.decode())
    except Outside:
        return False
    except (UnicodeDecodeError, v.Error):
        pass
    return True


def schedule_cases():
    import order_ref
    import order_check

    for index, s in enumerate(chain([order_check.program()], order_ref.tricky())):
        for mode in cli.COMMANDS:
            for diag in (0, 1):
                yield ("plan", index, -1), s.encode(), mode, diag


def jobs(schedule=False):
    previous = None
    excluded = 0
    for job in chain(
        schedule_cases() if schedule else (),
        extra(),
        tree_audit.programs(),
        cli.jobs(False),
        linear.quoted(),
    ):
        if job[1] != previous:
            previous = job[1]
            keep = supported(previous)
        if keep:
            yield job
        else:
            excluded += 1
    print("outside", excluded, flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--index", type=int, default=0)
    opt.add_argument("--shards", type=int, default=1)
    opt.add_argument("--schedule", action="store_true")
    args = opt.parse_args()
    assert 0 <= args.index < args.shards
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runs = [host.build(root / "python", None)]
        for cc in ("gcc", "clang"):
            runs.append(
                tree_host.build(root / cc, cc, bindings=True, schedule=args.schedule)
            )
        cli.audit(
            root, False, args.index, args.shards, 0, None, runs, jobs(args.schedule)
        )


if __name__ == "__main__":
    main()
