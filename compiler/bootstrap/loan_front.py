"""Recheck both sides of the array experiment with action-order diagnostics."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from array_front import cases, expected, series, single


def audit(old, new, root, shrink):
    prefix = (old / "prefix.h").read_bytes()
    assert prefix == (new / "prefix.h").read_bytes()
    lines = ([], [])
    counts = Counter()
    digest = sha256()
    paths = []
    seen = set()
    for case in cases():
        raw, before, after, sites = expected(case)
        assert raw not in seen
        seen.add(raw)
        reason = case.after if shrink else case.before
        initial = target = after if shrink else before
        if reason == "overlap" and case.python == "E_BORROW":
            if "~" in case.marked:
                assert case.group in ("index-site", "base-site", "push-site")
                marked = replace(case, marked=case.marked.replace("~", ""))
                same, base, extra, _ = expected(marked)
                target = extra if shrink else base
                assert same == raw and initial != target
                counts["corrected"] += 1
            else:
                counts["aligned"] += 1
        elif reason:
            counts["other"] += 1
        else:
            counts["success"] += 1
        path = root / f"{len(paths)}.nova"
        path.write_bytes(raw)
        paths.append(path)
        ca = single(old, prefix, raw, initial, sites)
        cb = single(new, prefix, raw, target, sites)
        assert ca == cb, case
        lines[0].append(initial or b"0\n")
        lines[1].append(target or b"0\n")
        for value in (raw, initial, ca, target, cb):
            digest.update(sha256(value).digest())
    assert len(paths) == 271
    assert counts["corrected"] == (18 if shrink else 6)
    assert counts["success"] == (65 if shrink else 5)
    series(old, paths, lines[0])
    series(new, paths, lines[1])
    print("array-shrink", shrink, "cases", len(paths), dict(counts))
    print("source, A error/C, B error/C", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("old", type=Path)
    args.add_argument("new", type=Path)
    args.add_argument("--array-shrink", action="store_true")
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(options.old, options.new, Path(work), options.array_shrink)
