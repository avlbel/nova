"""Repeat the common Python latency audit with two module graph sizes."""

from argparse import ArgumentParser
from pathlib import Path
import tempfile

import order_ref
import wide_time

BASE = "b8137f0a908175422ce71c28eddce2f0b277ebfd"
ROUNDS = 40


def records(n, cycle, reverse=False):
    types = [f"R{i}" for i in range(1, n)] + [f"R{n // 2}" if cycle else "i32"]
    rows = [f"struct R{i}{{x:{t}}}" for i, t in enumerate(types)]
    return "\n".join(rows[::-1] if reverse else rows) + "\nfn f(){}"


def inputs():
    data = wide_time.inputs()
    for n in (24, 768):
        data[f"chain{n}"] = order_ref.long_chain(n, False).encode()
        data[f"cycle{n}"] = order_ref.long_chain(n, True).encode()
        data[f"fan{n}"] = order_ref.fan(n).encode()
        data[f"types{n}"] = records(n, False).encode()
        data[f"loop{n}"] = records(n, True).encode()
    assert len(data) == 46
    return data


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    count = 1 if args.pilot else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            wide_time.run(Path(work), args.new, count, revision=BASE, corpus=inputs)
    wide_time.report(args.new or args.match, count, revision=BASE, corpus=inputs)
