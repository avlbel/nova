"""Private oracle for borrowlines, independent of the two calls in the repair."""

from array import array
from functools import lru_cache
from itertools import product
from random import Random
import sys


MAX = 2**64-1
SEED = 201780
DIVISOR = 65519


def expected(task, index, xs, n, limit):
    """Eliminate the mutable state using unreduced prefix sums.

    Before j >= 1 let T = sum(xs[:j]) + sum(ys[1:j]). With p = ys[j-1],
    old is congruent to T-p and the updated state to T+xs[j]. This holds
    at j=1 because p = xs[0] mod m. Appending y adds xs[j]+y to T,
    preserving both congruences. Substitute into each output formula and
    reduce only once per word. T uses unbounded Python integers.
    """
    assert task in ("E", "R") and 0 <= index < 8 and n >= 0
    size = min(len(xs), n)
    if not size:
        return []
    m, k = limit % DIVISOR + 2, index + 2
    total = xs[0]
    ys = [total % m]
    for j in range(1, size):
        word = xs[j]
        if task == "E":
            value = (k+1)*total + k*word - ys[-1]
        else:
            value = (k+1)*total + 2*word - k*ys[-1]
        ys.append(value % m)
        total += word + ys[-1]
    return ys


def vectors():
    # The first update has previous state 0, new state 3, previous output 2.
    # No coefficient from 2 through 9 can hide a stale read in this update.
    yield (2, 1, 7, 5), 4, 128
    yield (MAX, MAX, MAX-1, 2), 4, 65518
    words = (0, 1, 2, MAX)
    for length in range(5):
        for xs in product(words, repeat=length):
            for n, limit in product(range(6), words):
                yield xs, n, limit

    multiple = MAX - MAX % DIVISOR
    limits = (0, 1, 128, 65517, 65518, 65519, 65520, 2*65519-1, 2*65519,
              2**32-1, 2**32, multiple-1, multiple, multiple+1, MAX-1, MAX)
    rng = Random(SEED)
    for limit in limits:
        m = limit % DIVISOR + 2
        edge = (0, 1, m-1, m, m+1, 2*m-1, 2*m, 2*m+1, 2**32-1, 2**32, MAX-1, MAX)
        for n in (0, 1, 2, len(edge)-1, len(edge), len(edge)+1):
            yield edge, n, limit
        for length in (5, 15, 16, 31, 32, 63, 64, 127, 128, 511):
            xs = tuple(rng.choice((*edge, rng.getrandbits(64))) for _ in range(length))
            for n in (1, length-1, length, length+1):
                yield xs, n, limit
    for v, limit in product(words, repeat=2):
        yield (v,)*512, 512, limit


@lru_cache(maxsize=16)
def packet(task, index):
    buf = array("Q")
    assert buf.itemsize == 8 and sys.byteorder == "little"
    count = 0
    for xs, n, limit in vectors():
        ys = expected(task, index, xs, n, limit)
        assert len(ys) == min(len(xs), n) and len(xs) <= 512 and n <= 512
        buf.extend([len(xs), n, limit, *xs, *ys])
        count += 1
    return buf.tobytes(), count


def literal(task, index, xs, n, limit, fault=None):
    """Direct specification and intentional faults, for testing the oracle only."""
    size = min(len(xs), n)
    if not size:
        return []
    m = limit % (65518 if fault == "divisor" else 65519) + 2
    k = index + (3 if fault == "weight" else 2)
    ys = [xs[0] if fault == "raw head" else xs[0] % m]
    state = ys[0] if fault == "seed" else 0
    for j in range(1, size):
        old = state
        x = xs[j] % m
        prev = xs[j-1] % m if fault == "input" else ys[-1]
        state = (old + x + prev) % m
        if fault == "no feedback":
            state = (old + x) % m
        if fault == "no carry":
            state = (x + prev) % m
        if fault == "wrap":
            state = ((old + xs[j] + prev) & MAX) % m
        left = state if fault in ("late", "swap") else old
        right = old if fault in ("early", "swap") else state
        if task == "E":
            ys.append((left + right*k) % m)
        else:
            ys.append((left*k + x + right) % m)
    return ys


def audit():
    assert expected("E", 0, (2, 1, 7, 5), 4, 128) == [2, 6, 35, 128]
    assert expected("R", 0, (2, 1, 7, 5), 4, 128) == [2, 4, 27, 79]
    cases = list(vectors())
    assert len(set(cases)) == len(cases)
    faults = ("early", "late", "swap", "seed", "input", "no feedback",
              "no carry", "raw head", "wrap", "weight", "divisor")
    for task, index in product("ER", range(8)):
        raw, count = packet(task, index)
        assert count == len(cases)
        data = memoryview(raw).cast("Q")
        cursor = 0
        for xs, n, limit in cases:
            ys = literal(task, index, xs, n, limit)
            record = (len(xs), n, limit, *xs, *ys)
            assert tuple(data[cursor:cursor+len(record)]) == record
            cursor += len(record)
        assert cursor == len(data)
        for fault in faults:
            assert any(literal(task, index, *v, fault) != expected(task, index, *v)
                       for v in cases[:2]), (task, index, fault)
        for seed in (201781, 201782):
            words = list(range(256))*16
            Random(seed).shuffle(words)
            for xs in (words, sorted(words)):
                assert expected(task, index, xs, 4096, 128) == literal(task, index, xs, 4096, 128)
    print("cases", len(cases), "per export, exhaustive", 24*sum(4**i for i in range(5)))
    print("exports", 16, "faults detected", len(faults)*16, "long inputs", 16*4)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    audit()
