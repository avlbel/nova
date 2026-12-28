"""D130 packets. Predict extra *pairs* visited by the backward prefix scan."""
from random import Random
from struct import unpack_from
import sys
from unittest.mock import patch

import setup_open
import grid_inputs as grid
from grid_inputs import N, SMALL, native, digest

SEEDS = (201802, 201803)
EXTRA = ("dense", "split")
LARGE = grid.LARGE + EXTRA
ORDERS = grid.ORDERS + EXTRA
REPS = {**grid.REPS, **dict.fromkeys(EXTRA, 128)}
WINDOW = 1024


def positions(task, raw):
    """First decisive pair from the right per sum, or the end for residue zero.

    Find these in the *whole* array with D127, without consulting the cut,
    clipped intervals, deltas or the claimed answer in the header.
    """
    assert task in ("S", "T") and len(raw) >= 56 and sys.byteorder == "little"
    n, _, *answer = unpack_from("<QQ5q", raw)
    bases = grid.judge.BASES[task]
    width = len(native.FIELDS[task])
    assert n <= N and len(raw) == 56 + n*width*4
    words = memoryview(raw)[56:].cast("i")
    pairs = max(n-1, 0)
    offsets = range(0, pairs*width, width)
    if task == "S":
        hits = [i for i in offsets if words[i] != words[i+width]]
    else:
        hits = [i for i in offsets if words[i+1] < words[i+width]]
    expected = [len(hits), 0, 0, 0, 0]
    result = []
    for j, base in enumerate(bases):
        col = width - len(bases) + j
        total = sum(words[i+col] for i in hits)
        residue = total % base
        position, low = pairs, residue
        if residue:
            t = residue
            for i in reversed(hits):
                x = words[i+col]
                t -= x % base if x >= 0 else -((-x) % base)
                if t <= 0 or t >= base:
                    position = i // width
                    if t >= base:
                        low -= base
                    break
            else:
                raise AssertionError("unresolved at empty prefix")
        result.append(position)
        expected[1+2*j:3+2*j] = (total-low)//base, low
    assert answer == expected, (task, answer, expected)
    return tuple(result)


def forecast(task, raw):
    """Return prefix length, state after the suffix, and extra pair visits."""
    last_needed = min(positions(task, raw))
    stop, path = grid.suffix(task, raw)
    reads = max(0, stop-last_needed)
    assert path == "open" or reads == 0
    return stop, path, reads


def stress(task, label, seed, n=N):
    """All pairs selected. Only the anchors have non-zero signed remainders."""
    assert label in EXTRA and seed in SEEDS and WINDOW+2 <= n <= N
    rng = Random(f"{seed}/{task}/{label}")
    sign = 1 if seed == SEEDS[0] else -1
    base = grid.judge.BASES[task][0]
    anchor, value = 0, sign
    if label == "split":
        if task == "S":
            anchor = (n-1-WINDOW)//2
        else:
            anchor, value = n-2, sign*(base-1)
    for i in range(n-1):
        a = value if i == anchor else rng.randrange(-2**31, 2**31, base)
        b = -sign if i == 0 else rng.randrange(-2**31, 2**31, 524288)
        yield 1, a, b
    yield 0, -17, 91


def inputs(seed):
    assert seed in SEEDS
    # Reuse the fifteen original shapes with a fresh seed. Never write the old archives.
    with patch.object(grid.trial, "SEEDS", SEEDS):
        packets = grid.inputs(seed)
    for label in EXTRA:
        for task in grid.trial.rt.TASKS:
            rows = list(native.records(task, stress(task, label, seed)))
            raw = native.packet(task, rows, REPS[label])
            n, reps, count, h1, l1, h2, l2 = unpack_from("<QQ5q", raw)
            assert n == N and count == N-1
            desc = dict(task=task, order=label, n=n, reps=reps, count=count,
                        h1=h1, l1=l1, h2=h2, l2=l2, stop=N-1-WINDOW, path="open",
                        inputs=digest(raw[56:]), outputs=digest(raw[16:56]))
            packets[task, label] = raw, desc
    for (task, label), (raw, desc) in packets.items():
        stop, path, reads = forecast(task, raw)
        assert (desc["stop"], desc["path"]) == (stop, path)
        if label in EXTRA:
            assert reads == ((stop+1)//2 if (task, label) == ("S", "split") else stop)
        desc["readbacks"] = reads
    return packets


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for seed in SEEDS:
        for (task, label), (_, d) in inputs(seed).items():
            print(seed, task, label, d["stop"], d["path"], d["readbacks"])
