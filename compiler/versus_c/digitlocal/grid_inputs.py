"""Generate identical event sequences for the two sparse cases and label the suffix."""
from array import array
from itertools import chain
from random import Random
from struct import pack, unpack_from

import local_time as trial
import judge
from cases import digest

native = trial.rt.native
N = native.N
SMALL = (0, 1, 2, 8, 17, 33, 257, 1024, 1025)
LARGE = ("late", "early", "none", "all", "random", "grouped")
ORDERS = tuple(str(n) for n in SMALL) + LARGE
REPS = {label: (65536 if n <= 33 else 8192 if n == 257 else 2048 if n <= 1025 else 128)
        for label, n in zip(ORDERS, (*SMALL, *([N] * len(LARGE))), strict=True)}


def sample(label, seed):
    rng = Random(f"{seed}/{label if label not in ('late', 'early') else 'sparse'}")
    n = N if label in LARGE else int(label)
    pairs = max(n - 1, 0)
    hits = bytearray(pairs)
    if pairs and label != "none":
        if label == "all":
            hits[:] = bytes([1]) * pairs
        else:
            last = pairs - 1 - (1024 if label == "early" else 0)
            hits[last] = 1
            others = 127 if label in ("late", "early") else n // 2 - 1
            for i in rng.sample(range(min(last, pairs - 1025) if label in ("late", "early") else last),
                                others):
                hits[i] = 1
    for i, hit in enumerate(hits):
        if hit and i == (pairs - 1 - (1024 if label == "early" else 0)):
            yield hit, 524287, -524287
        else:
            yield hit, rng.getrandbits(32)-2**31, rng.getrandbits(32)-2**31
    if n:
        yield 0, -17, 91


def suffix(task, raw):
    """The unresolved interval is the intersection of shifted open (0,R) intervals."""
    n, = unpack_from("<Q", raw)
    pairs = max(n - 1, 0)
    bases = judge.BASES[task]
    width = len(native.FIELDS[task])
    words = memoryview(raw)[56:].cast("i")
    sums, lows, highs = [0]*len(bases), [0]*len(bases), [0]*len(bases)
    stop = pairs
    while stop and pairs - stop < 1024:
        stop -= 1
        i = stop * width
        if not (words[i] != words[i+width] if task == "S" else words[i+1] < words[i+width]):
            continue
        for j, r in enumerate(bases):
            x = words[i + width - len(bases) + j]
            sums[j] += (1 if x >= 0 else -1) * (abs(x) % r)
            lows[j], highs[j] = min(lows[j], sums[j]), max(highs[j], sums[j])
        if all(hi-lo >= r-1 for hi, lo, r in zip(highs, lows, bases, strict=True)):
            return stop, "closed"
    return stop, "open"


def inputs(seed):
    assert seed in trial.SEEDS and N == 131072 and array("i").itemsize == 4
    # Keep the canonical generator's two orders without changing its module globals.
    rng = Random(seed)
    bits = [1]*(N//2) + [0]*(N-1-N//2)
    rng.shuffle(bits)
    plain = [(bit, rng.getrandbits(32)-2**31, rng.getrandbits(32)-2**31) for bit in bits]
    packets = {}
    for label in ORDERS:
        if label in ("random", "grouped"):
            events = sorted(plain, key=lambda x:x[0]) if label == "grouped" else plain
            entries = chain(events, [(0, -17, 91)])
        else:
            entries = sample(label, seed)
        events = list(entries)
        for task in trial.rt.TASKS:
            rows = list(native.records(task, events))
            raw = native.packet(task, rows, REPS[label])
            n, reps, count, h1, l1, h2, l2 = unpack_from("<QQ5q", raw)
            stop, path = suffix(task, raw)
            if label == "early":
                assert count == 128 and stop == N-1025 and path == "open"
                assert raw[16:56] == packets[task, "late"][0][16:56]
            elif label == "none":
                assert count == 0 and stop == N-1025 and path == "open"
            elif label == "grouped":
                assert raw[16:56] == packets[task, "random"][0][16:56]
            elif label != "random" and n >= 2:
                assert stop == n-2 and path == "closed"
                assert count == (128 if label == "late" else N-1 if label == "all" else n//2)
            desc = dict(task=task, order=label, n=n, reps=reps, count=count, h1=h1, l1=l1,
                        h2=h2, l2=l2, stop=stop, path=path, inputs=digest(raw[56:]),
                        outputs=digest(raw[16:56]))
            packets[task, label] = raw, desc
    return packets
