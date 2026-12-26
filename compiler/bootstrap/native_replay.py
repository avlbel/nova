"""Replay B4 decisions on all six historical input groups without timing."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import driver_check as dc
from native_check import HERE, check, decision


def group(paths, index):
    emitter, gcc, clang = paths
    digest, answers = sha256(), sha256()
    counts, admitted = Counter(), set()
    for i, text in enumerate(dc.inputs(10000, None if index == 0 else index - 1)):
        raw = text.encode()
        status, body, error = dc.invoke(emitter, raw, dc.FLAG)
        for exe in (gcc, clang):
            assert check(exe, raw) == (status, error), (index, i, exe.name, raw[:90])
        key = sha256(raw).digest()
        if status:
            code = dc.decode(raw, error)["code"]
        else:
            assert body
            code = "ok"
            if key not in admitted:
                assert decision(text) == "ok", (index, i, text[:200])
                admitted.add(key)
        counts[code] += 1
        digest.update(key + sha256(body).digest() + sha256(error).digest())
        answers.update(key + bytes([status]) + sha256(error).digest())
    return index, counts, admitted, digest.hexdigest(), answers.hexdigest()


def replay(kits, jobs):

    with tempfile.TemporaryDirectory() as work:
        paths = [kits[0] / "emit"]
        for cc, kit in zip(("gcc", "clang"), kits, strict=True):
            dest = Path(work) / cc
            sp.run(["bash", "build_check.sh", "--cc", cc, kit, dest], cwd=HERE, check=True, timeout=120)
            paths.append(dest)
        baseline = (HERE / "diagnostic-results/admitted.txt").read_text().splitlines()
        expected = [line.split()[-1] for line in baseline if line.startswith("largest ")]
        assert len(expected) == 6
        counts, accepted = Counter(), set()
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            rows = pool.map(group, [paths] * 6, range(6))
            for want, row in zip(expected, rows, strict=True):
                i, partial, seen, original, replies = row
                print(i, partial.total(), partial["ok"], len(seen - accepted), original, replies, flush=True)
                assert original == want, (i, original, want)
                counts.update(partial)
                accepted.update(seen)
        print("all", counts.total(), len(accepted), dict(sorted(counts.items())))
        assert (counts.total(), counts["ok"], len(accepted)) == (200575, 5087, 1803)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=2)
    opt.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    args = opt.parse_args()
    replay([p.resolve() for p in args.kits], args.jobs)
