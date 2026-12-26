"""Recheck the admitted corpus after allowing a discarded direct call."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess as sp

import driver_check as dc
from native_check import HERE, decision
from native_replay import group


def trace(old, kit, index, expected, observed):
    before, after = sha256(), sha256()
    changed = 0
    for i, text in enumerate(dc.inputs(10000, None if index == 0 else index - 1)):
        raw = text.encode()
        revisions = []
        for source, digest in ((old, before), (kit, after)):
            result = dc.invoke(source / "emit", raw, dc.FLAG)
            status, body, error = result
            digest.update(sha256(raw).digest() + sha256(body).digest() + sha256(error).digest())
            revisions.append(result)
        previous, current = revisions
        if previous == current:
            continue
        reason = dc.decode(raw, previous[2])
        assert previous[0] == 2 and (reason["code"], reason["reason"]) == ("B4_CHECK", "type_mismatch")
        outcome = dc.decode(raw, current[2])["reason"] if current[0] else "ok"
        py = decision(text)
        if current[0] == 0:
            assert py == "ok"
            unit = (kit / "prefix.h").read_bytes() + current[1]
            for cc in ("gcc", "clang"):
                sp.run([cc, "-std=c11", "-pedantic-errors", "-fsyntax-only", "-x", "c", "-"],
                       input=unit, timeout=30, check=True)
        changed += 1
        print("delta", index, i, sha256(raw).hexdigest(), py, outcome, flush=True)
    assert changed and before.hexdigest() == expected and after.hexdigest() == observed
    return changed


def audit(old, gcc, clang, jobs):
    paths = (gcc / "emit", gcc / "check", clang / "check")
    logs = (HERE / "diagnostic-results/admitted.txt").read_text().splitlines()
    expected = [line.split()[-1] for line in logs if line.startswith("largest ")]
    assert len(expected) == 6
    accepted = set()
    changed = total = ok = 0
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for want, row in zip(expected, pool.map(group, [paths] * 6, range(6)), strict=True):
            i, counts, seen, digest, replies = row
            print(i, counts.total(), counts["ok"], len(seen - accepted), digest, replies, flush=True)
            if digest != want:
                changed += trace(old, gcc, i, want, digest)
            total += counts.total()
            ok += counts["ok"]
            accepted.update(seen)
    assert total == 200575
    print("verified", total, ok, len(accepted), "changed", changed)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("original", type=Path)
    opt.add_argument("variant_gcc", type=Path)
    opt.add_argument("variant_clang", type=Path)
    opt.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    args = opt.parse_args()
    audit(args.original.resolve(), args.variant_gcc.resolve(), args.variant_clang.resolve(), args.jobs)
