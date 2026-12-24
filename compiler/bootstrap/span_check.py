"""Audit every transfer result, then compare the externally visible outcome."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import islice
from pathlib import Path
import struct
import tempfile

import flow_kit
import index_check as index
import names_check
import path_edits
import span_cases as cases

path = index.path
flow = path.flow
REQUEST = struct.Struct("<7Q")


def program():
    return index.program() + (flow.HERE / "span.nova").read_text()


def execute(runners, batch):
    return flow.execute(runners, batch, REQUEST)


def edits(runners, batch):
    # Compare with the original 2581 hash, which covers six words and text.
    expanded = [(*args, 2 * args[3]) for args in batch]
    data, raw = execute(runners, expanded)
    canonical = bytearray()
    pos = 0
    for args in batch:
        size, *limits = REQUEST.unpack_from(data, pos)
        assert tuple(limits[:-1]) == args[1:] and limits[-1] == 2 * args[3]
        canonical.extend(data[pos : pos + path.REQUEST.size])
        pos += REQUEST.size
        canonical.extend(data[pos : pos + size])
        pos += size
    assert pos == len(data)
    return canonical, raw


def requests(smoke):
    for call, answer in index.directed(smoke):
        yield (*call, 2 * call[3]), answer
    rows = cases.mixed()
    if smoke:
        rows = islice(rows, 12)
    total = 0
    for _, text, answer in rows:
        n = len(cases.tokens(text))
        yield (text, n, n, n, n, 16 * n, 2 * n), answer
        total += 1
    print("mixed", total)
    yield from cases.bounds()


def build(root, args):
    if args.kits:
        code = flow_kit.emit(args.kits, program().encode())
        print("C", len(code), sha256(code).hexdigest())
        return flow_kit.build(root, code, "span_probe.c", args.sanitize)
    return names_check.build(root, args.smoke, args.sanitize, program, "span_probe.c")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        runners = build(Path(work), args)
        print("sanitize", args.sanitize, *runners, flush=True)
        index.replay(runners, requests(args.smoke), execute)
        if not args.smoke:
            path_edits.audit(runners, 100000, edits)
