"""Complete little-endian frames and independent answers for Flights."""
from bisect import bisect_left
from functools import lru_cache
from hashlib import sha256
import json
from random import Random
from struct import Struct

FLIGHT = Struct("<QQ")
START = Struct("<97Q")
OUTPUT = Struct("<96Q")
PARTS = ("mixed", "grouped")
MAX_SEED = 2**32-1
LIMIT = 2**20
EXAMPLE = ((23,499), (0,500), (1,1000), (0,20000))


def digest(data):
    return sha256(data).hexdigest()


def frame(rows, initial, shift):
    """Use inclusive upper bounds and separate counters and amounts."""
    assert len(rows) <= LIMIT and 0 <= shift < 24
    assert len(initial) == 96 and all(0 <= word <= MAX_SEED for word in initial)
    amount = list(initial[:24])
    count = [list(initial[i:i+24]) for i in range(24,96,24)]
    raw = bytearray(START.pack(len(rows), *initial))
    for hour, miles in rows:
        assert 0 <= hour < 24 and 0 <= miles <= 20000
        raw += FLIGHT.pack(hour, miles)
        key = hour + shift
        if key >= 24:
            key -= 24
        band = bisect_left((499,999), miles)
        count[band][key] += 1
        if band == 2:
            amount[key] += miles
    return bytes(raw), OUTPUT.pack(*amount, *count[0], *count[1], *count[2])


def cases(shift):
    yield frame(EXAMPLE, [0]*96, shift)
    hours = (0, 23, 18, 19, 1, 2, 22)
    edges = (0, 1, 498, 499, 500, 501, 998, 999, 1000, 1001, 19999, 20000)
    rng = Random(29173)
    for group in (
        [(h,m) for h in hours for m in edges],
        [(h,m) for m in (499, 500, 999, 1000, 20000) for h in range(24)],
        [(23,1000), (23,20000), (23,500), (23,499)]*8,
        [(rng.randrange(24),rng.randrange(20001)) for _ in range(96)],
    ):
        initial = [rng.randrange(MAX_SEED+1) for _ in range(96)]
        for n in range(len(group)+1):
            yield frame(group[:n], initial, shift)
    yield frame([(19,20000)]*LIMIT, [MAX_SEED]*96, shift)


@lru_cache(maxsize=4)
def fixtures(shift, public=False):
    if public:
        raw, expected = frame(EXAMPLE, [0]*96, shift)
        return raw, (expected,)
    raw, expected = zip(*cases(shift))
    return b"".join(raw), expected


def workloads():
    rng = Random(29170)
    ranges = ((0,500),(500,1000),(1000,20001))
    rows = [(rng.randrange(24), rng.randrange(*rng.choice(ranges))) for _ in range(524288)]
    initial = [rng.randrange(MAX_SEED+1) for _ in range(96)]
    mixed, grouped = PARTS
    yield mixed, frame(rows, initial, 5)
    rows.sort(key=lambda r:r[1])
    yield grouped, frame(rows, initial, 5)


def fingerprints():
    result = {}
    for shift in (0,5):
        for public in (True,False):
            raw, words = fixtures(shift, public)
            key = ("public" if public else "hidden")+str(shift)
            result[key] = dict(input=digest(raw), expected=digest(b"".join(words)), cases=len(words))
    for part, (raw, expected) in workloads():
        result[part] = dict(input=digest(raw), expected=digest(expected), cases=1)
    assert result["mixed"]["expected"] == result["grouped"]["expected"]
    return result


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print(json.dumps(fingerprints(), indent=1, sort_keys=True))
