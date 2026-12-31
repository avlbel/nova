"""Compare matching emitters directly and check the frozen plain pair decisions."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[2] / "bootstrap"
sys.path.insert(0, str(HERE))
import driver_check as dc


def collect(item):
    emitter, index, live = item
    digest, answers = sha256(), sha256()
    accepted = set()
    ok = n = 0
    from reset_count_replay import inputs
    records = dc.inputs(10000, None) if live else inputs(index)
    for text in records:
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


def replay(owner, variant, jobs, live):
    archive = HERE / "pair-results/counter.txt"
    expected = [s.split() for s in archive.read_text().splitlines() if s.startswith("group ")]
    assert len(expected) == 6
    accepted = set()
    n = ok = 0
    tasks = [(kit/"emit", i, live) for i in range(1 if live else 6)
             for kit in (owner, variant)]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        groups = iter(pool.map(collect, tasks))
        for index in range(len(tasks)//2):
            ordinary, changed = next(groups), next(groups)
            i, size, passed, seen, digest, answers = ordinary
            assert i == index
            if ordinary != changed:
                raise ValueError(f"group {i}: compare {ordinary[4:]} vs {changed[4:]}")
            row = expected[i]
            assert (i, size, passed) == tuple(int(row[j]) for j in (1, 2, 4))
            if not live:
                assert row[6] == "decisions" and answers == row[8], (i, answers)
            print(i, size, passed, len(seen - accepted), digest, answers, flush=True)
            n += size
            ok += passed
            accepted.update(seen)
    if live:
        assert (n, ok, len(accepted)) == (31155, 852, 462)
    else:
        assert (n, ok) == (200575, 5714)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("owner", type=Path)
    opt.add_argument("candidate", type=Path)
    opt.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    opt.add_argument("--live-first", action="store_true", help="only group zero with today's generator")
    args = opt.parse_args()
    replay(args.owner.resolve(), args.candidate.resolve(), args.jobs, args.live_first)
