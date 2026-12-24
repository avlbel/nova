"""Audit new answers against Compiler and preserve every non-profile response."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess as sp

import path_cases
import path_edits
import refs_check as refs
import refs_calls


def invoke(tool, raw):
    p = sp.run([tool], input=raw, timeout=15, capture_output=True)
    assert not p.stderr and p.returncode in (0, 2), (tool, raw[:200], p.stderr[:300])
    return p.returncode, p.stdout


def replay(old, tools, draws, unit=False, calls=False):
    digest = sha256()
    counts = Counter()
    seen = set()
    profile = refs.wire("profile")
    unknown = {refs.wire(k): k for k in ("profile", "bind", "parse", "limit")}
    if calls:
        import substitute_check
        sources = (call[0] for call, _ in substitute_check.edits(draws))
    elif unit:
        import unit_check
        sources = (call[0] for call, _ in unit_check.edits(draws))
    else:
        sources = path_edits.edits(draws)
    for text in sources:
        if text in seen:
            continue
        seen.add(text)
        raw = text.encode()
        before = invoke(old, raw)
        left, right = [invoke(tool, raw) for tool in tools]
        assert left == right, (text, left, right)
        if before != profile:
            assert before == left, (text, before, left)
        if left[0] == 2:
            counts[unknown[left]] += 1
        else:
            answer = refs_calls.oracle(text) if calls else path_cases.full(text)
            assert left == refs.wire(answer), (text, left, answer)
            counts["extra" if before == profile else "preserved"] += 1
        digest.update(len(raw).to_bytes(8, "little"))
        digest.update(raw)
        digest.update(before[1])
        digest.update(left[1])
    print(
        "seed",
        2671 if calls else 2642 if unit else path_edits.SEED,
        "draws",
        draws,
        "unique",
        len(seen),
        dict(sorted(counts.items())),
    )
    print("sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("baseline", type=Path)
    opt.add_argument("tools", type=Path, nargs=2)
    opt.add_argument("--count", type=int, default=12000)
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--unit", action="store_true")
    mode.add_argument("--calls", action="store_true")
    args = opt.parse_args()
    if args.count < 1:
        opt.error("positive count required")
    replay(
        args.baseline.resolve(strict=True),
        [t.resolve(strict=True) for t in args.tools],
        args.count,
        args.unit,
        args.calls,
    )
