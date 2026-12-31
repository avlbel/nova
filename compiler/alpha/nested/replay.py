"""Compare both historical owner digests using only the A15.2 emitter."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[2] / "bootstrap"
sys.path.insert(0, str(HERE))
import driver_check as dc


def collect(item):
    emitter, index = item
    digest, answers = sha256(), sha256()
    accepted = set()
    ok = n = 0
    for text in dc.inputs(10000, None if index == 0 else index - 1):
        raw = text.encode()
        status, body, error = dc.invoke(emitter, raw, dc.FLAG)
        key = sha256(raw).digest()
        if status:
            dc.decode(raw, error)
        else:
            assert body
            accepted.add(key)
            ok += 1
        message = sha256(error).digest()
        digest.update(key + sha256(body).digest() + message)
        answers.update(key + bytes([status]) + message)
        n += 1
    return index, n, ok, accepted, digest.hexdigest(), answers.hexdigest()


def replay(emitter, jobs):
    path = HERE / "diagnostic-results/owner-replay.txt"
    expected = [line for line in path.read_text().splitlines() if line[:1].isdigit()]
    assert len(expected) == 6
    accepted = set()
    n = ok = 0
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        groups = pool.map(collect, [(emitter, i) for i in range(6)])
        for want, row in zip(expected, groups, strict=True):
            i, size, passed, seen, digest, answers = row
            line = f"{i} {size} {passed} {len(seen-accepted)} {digest} {answers}"
            print(line, flush=True)
            assert line == want, (i, want, line)
            n += size
            ok += passed
            accepted.update(seen)
    assert (n, ok, len(accepted)) == (200575, 5649, 2129)
    print("verified", n, ok, len(accepted))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    args = opt.parse_args()
    replay(args.kit.resolve() / "emit", args.jobs)
