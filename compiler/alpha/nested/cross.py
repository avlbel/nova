"""Run both standalone A15.2 checkers and the second emitter on frozen inputs."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

from replay import HERE, collect
from native_check import check
from reset_count_replay import inputs


def decisions(exe, index):
    digest = sha256()
    seen = set()
    size = passed = 0
    for text in inputs(index):
        raw = text.encode()
        status, error = check(exe, raw)
        key = sha256(raw).digest()
        digest.update(key + bytes([status]) + sha256(error).digest())
        size += 1
        if status == 0:
            seen.add(key)
            passed += 1
    return index, size, passed, seen, digest.hexdigest()


def run(item):
    exe, index = item
    if exe.name == "emit":
        return collect((exe, index, False))
    return decisions(exe, index)


def compare(index, emission, gcc, clang, expected):
    i, size, passed, seen, code, answers = emission
    if i != index or (i, size, passed, answers) != expected:
        raise ValueError(f"group {index}: Clang emit differs from owner decisions")
    for cc, row in (("gcc", gcc), ("clang", clang)):
        if row != (i, size, passed, seen, answers):
            raise ValueError(f"group {index}: {cc} check differs from Clang emit")
    return seen, code, answers


def audit(gcc, clang, jobs):
    path = HERE / "pair-results/counter.txt"
    rows = [s.split() for s in path.read_text().splitlines() if s.startswith("group ")]
    assert len(rows) == 6
    tasks = [(exe, i) for i in range(6)
             for exe in (clang/"emit", gcc/"check", clang/"check")]
    accepted = set()
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        results = iter(pool.map(run, tasks))
        for index, row in enumerate(rows):
            assert row[6] == "decisions"
            expected = int(row[1]), int(row[2]), int(row[4]), row[8]
            seen, code, answers = compare(index, next(results), next(results),
                                           next(results), expected)
            print(index, *expected[1:3], len(seen - accepted), code, answers, flush=True)
            accepted.update(seen)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("gcc", type=Path)
    opt.add_argument("clang", type=Path)
    opt.add_argument("--jobs", type=int, default=3, choices=range(1, 7))
    args = opt.parse_args()
    audit(args.gcc.resolve(), args.clang.resolve(), args.jobs)
