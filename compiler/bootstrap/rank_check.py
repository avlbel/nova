"""Check all ordered pairs in the saved prefix against independent executions."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import flow_kit
import names_check
import path_check
import rank_cases
import verify as v


def program():
    return path_check.program() + (v.HERE / "rank.nova").read_text()


def expected_size(n):
    return sum(k * (1 + 5 * i) for i, k in enumerate(rank_cases.SIZES[: n + 1]))


def verify(prefix, n):
    lengths = rank_cases.SIZES[: n + 1]
    manifest = (v.HERE / "diagnostic-results/rank-input.txt").read_text().splitlines()
    depth, count, size, digest = manifest[n].split()
    assert (int(depth), int(count), int(size)) == (n, lengths[-1], expected_size(n))
    got = sha256()
    prefix.seek(0)
    while chunk := prefix.read(1 << 20):
        got.update(chunk)
    assert prefix.tell() == int(size) and got.hexdigest() == digest


def replay(tools, prefix, n):
    verify(prefix, n)
    sizes = rank_cases.SIZES[: n + 1]
    total = sum(sizes)
    pairs = sum(k * i * i for i, k in enumerate(sizes))
    first = None
    for tool in tools.values():
        prefix.seek(0)
        p = sp.run([tool], stdin=prefix, capture_output=True, timeout=600)
        assert not p.returncode and not p.stderr, (
            tool.name,
            p.returncode,
            p.stderr[:500],
        )
        assert first is None or p.stdout == first
        first = p.stdout
    assert first.startswith(f"cases {total} pairs {pairs} reached ".encode())
    counts = first.splitlines()[1].split()
    assert min(map(int, counts[3::2])) > 0
    print(first.decode(), end="", flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    inp = opt.add_mutually_exclusive_group(required=True)
    inp.add_argument("--input", type=Path)
    inp.add_argument("--smoke", action="store_true")
    opt.add_argument("--through", type=int, choices=(7, 8))
    opt.add_argument("--kits", nargs=2, type=Path)
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    if args.smoke and (args.through or args.kits or args.sanitize):
        opt.error("--smoke is standalone")
    n = 5 if args.smoke else args.through or 7
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as prefix:
        if args.smoke:
            rank_cases.write(prefix, n)
        else:
            remaining = expected_size(n)
            with args.input.open("rb") as src:
                while remaining:
                    data = src.read(min(remaining, 1 << 20))
                    if not data:
                        raise ValueError("truncated input")
                    prefix.write(data)
                    remaining -= len(data)
        root = Path(work)
        if args.kits:
            code = flow_kit.emit(args.kits, program().encode())
            print("C", len(code), sha256(code).hexdigest())
            tools = flow_kit.build(root, code, "rank_probe.c", args.sanitize)
        else:
            tools = names_check.build(
                root, args.smoke, args.sanitize, program, "rank_probe.c"
            )
        print("through", n, "sanitize", args.sanitize, *tools, flush=True)
        replay(tools, prefix, n)


if __name__ == "__main__":
    main()
