"""Check guard lowering against the complete previous C, including the trap locations."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import subprocess as sp

import driver_check as dc
from native_check import CC, HERE, check

# An independent rule on the old C. Require the exact same variable on
# both sides, a size_t unit, the completed condition, and the original site.
BLOCK = re.compile(
    rb"^if\((t\d+)\)\{\nsize_t (t\d+)=(v\d+);\nsize_t (t\d+)=1ULL;\n"
    rb"""size_t (t\d+)=nv_unsigned\(\2,'\+',\4,("[0-9]+:[0-9]+")\);\n\3=\5;\n\}\n""",
    re.M,
)
REPLACEMENT = rb"""\3=nv_unsigned(\3,'+',\1,\6);\n"""


def compare(old, new, context, prefix):
    assert old[0] == new[0] and old[2] == new[2], context
    if old == new:
        return 0
    assert old[0] == 0
    expected, n = BLOCK.subn(REPLACEMENT, old[1])
    assert n > 0 and expected == new[1], context
    for cc in CC:
        sp.run([cc, "-std=c11", "-pedantic-errors", "-fsyntax-only", "-x", "c", "-"],
               input=prefix + new[1], check=True, timeout=30)
    return n


def group(paths, index):
    old, gcc, clang = paths
    before, after, answers = sha256(), sha256(), sha256()
    prefix = (gcc / "prefix.h").read_bytes()
    assert prefix == (old / "prefix.h").read_bytes() == (clang / "prefix.h").read_bytes()
    changed = {}
    total = ok = sites = count = 0
    for i, text in enumerate(dc.inputs(10000, None if index == 0 else index - 1)):
        raw = text.encode()
        key = sha256(raw).digest()
        previous = dc.invoke(old / "emit", raw, dc.FLAG)
        current = dc.invoke(gcc / "emit", raw, dc.FLAG)
        for kit in (gcc, clang):
            assert check(kit / "check", raw) == (current[0], current[2]), (index, i)
        n = compare(previous, current, (index, i), prefix)
        if n:
            assert dc.invoke(clang / "emit", raw, dc.FLAG) == current
            assert changed.setdefault(key, n) == n
            count += 1
            sites += n
        for digest, (_, body, error) in ((before, previous), (after, current)):
            digest.update(key + sha256(body).digest() + sha256(error).digest())
        answers.update(key + bytes([current[0]]) + sha256(current[2]).digest())
        total += 1
        ok += current[0] == 0
    return (index, total, ok, count, sites, before.hexdigest(), after.hexdigest(),
            answers.hexdigest(), changed)


def audit(paths, jobs):
    log = (HERE / "diagnostic-results/owner-replay.txt").read_text().splitlines()
    expected = [line.split() for line in log if line[:1].isdigit()]
    assert len(expected) == 6
    total = ok = changed = hits = 0
    unique = {}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for want, row in zip(expected, pool.map(group, [paths] * 6, range(6)), strict=True):
            i, size, accepted, count, sites, before, after, answers, partial = row
            assert list(map(str, (i, size, accepted))) == want[:3]
            assert [before, answers] == want[4:]
            print(*row[:-1], flush=True)
            total += size
            ok += accepted
            changed += count
            hits += sites
            for key, n in partial.items():
                assert unique.setdefault(key, n) == n
    assert (total, ok) == (200575, 5649) and changed
    print("verified", total, ok, "changed", changed, hits, "unique", len(unique), sum(unique.values()))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=3)
    opt.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    args = opt.parse_args()
    audit([p.resolve() for p in args.kits], args.jobs)
