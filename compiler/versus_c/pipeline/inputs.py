"""Deterministic raw columns and an independent, integer-only oracle."""

from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
TASKS = ("clock", "blend", "stock")
TOP = (1 << 64) - 1
SEED = 201201
ORDERS = ("repeat", "distinct", "grouped")


def expected(task, row):
    x, y, z = row
    if task == "clock":
        if not (x < 24 and y < 60 and z < 60):
            return None
        minute = x * 60 + y
        return (minute * 60 + z, minute // 15, 100 * x + y)
    if task == "blend":
        a, b, w = x & 65535, y & 65535, z & 15
        value = a + ((b - a) * w // 16)
        # 65535 is odd, so there is no rounding tie.
        return (value, (value + 128) // 257, (value * 200 + 65535) // 131070)
    assert task == "stock"
    value = sum(v & 4095 for v in row)
    boxes = -(-value // 24)
    return (value, boxes, 24 * boxes - value)


def pack(rows):
    return [r[i] for i in range(3) for r in rows]


def outputs(task, rows, stages="both", sentinel=TOP):
    n = len(rows)
    out = [sentinel] * (3 * n)
    for i, row in enumerate(rows):
        value = expected(task, row)
        if value is None:
            out[n * 2] = i
            return out
        out[i] = value[0]
    for i, row in enumerate(rows):
        if stages in ("both", "left"):
            out[n + i] = expected(task, row)[1]
        if stages in ("both", "right"):
            out[2 * n + i] = expected(task, row)[2]
    return out


def edges(task, top=TOP):
    if task == "clock":
        return [(0, 0, 0), (23, 59, 59), (1, 14, 59), (1, 15, 0), (12, 0, 1), (0, 59, 59)]
    return [
        (0, 0, 0),
        (1, 2, 3),
        (top, top, top),
        (65535, 0, 0),
        (0, 65535, 15),
        (top, 0, 15),
        (0, top, 0),
        (4095, 4096, 4097),
        (65536, 65534, 16),
        (23, 1, 1),
        (23, 1, 0),
    ]


def values(rng, task, count=1024, top=TOP):
    rows = set(edges(task, top))
    while len(rows) < count:
        if task == "clock":
            rows.add((rng.randrange(24), rng.randrange(60), rng.randrange(60)))
        else:
            rows.add(tuple(rng.randint(0, top) for _ in range(3)))
    return sorted(rows)


def orders(task, seed=SEED):
    rng = Random(seed + TASKS.index(task))
    rows = values(rng, task)
    chunks = [rng.sample(rows, len(rows)) for _ in range(8)]
    all_rows = sum(chunks, [])
    grouped = sorted(all_rows, key=lambda row: expected(task, row)[0])
    return dict(zip(ORDERS, (chunks[0] * 8, all_rows, grouped), strict=True))


def probes(task, top=TOP):
    yield []
    for row in edges(task, top):
        yield [row]
    xs = values(Random(201202), task, 2048, top)
    for n in (2, 7, 8, 9, 15, 16, 17, 255, 256, 257, 2047):
        yield xs[:n]
    if task == "clock":
        for j, bad in enumerate(((24, 0, 0), (1, 60, 1), (2, 2, 60), (top, top, top))):
            for i in (0, 1, 7, 16, 255, 512):
                yield xs[:i] + [bad]
                yield xs[:i] + [bad, xs[j], (24, 60, 60)] + xs[:3]
        for start in range(0, 86400, 8192):
            yield [
                (k // 3600, k // 60 % 60, k % 60) for k in range(start, min(86400, start + 8192))
            ]
    else:
        for start in range(0, 65536 if task == "blend" else 3 * 4095 + 1, 8192):
            stop = min(start + 8192, 65536 if task == "blend" else 3 * 4095 + 1)
            if task == "blend":
                yield [(i, i, i % 16) for i in range(start, stop)]
            else:
                yield [
                    (min(i, 4095), min(4095, max(i - 4095, 0)), max(i - 8190, 0))
                    for i in range(start, stop)
                ]
