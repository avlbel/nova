"""Inputs and integer reference, independent of Nova generation."""

from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
TASKS = ("raster", "fare", "page", "telemetry")
CALLS = TASKS + ("partial",)
TOP = (1 << 64) - 1
SIZES = {31: 32768, 1024: 12288, 8191: 4096}
ORDERS = ("repeat", "shuffle", "grouped")


def module(case):
    return "page" if case == "partial" else case


def width(case):
    return 4 if case == "telemetry" else 3


def source(case, changed=False):
    key = module(case)
    text = (HERE / (key + ".nova")).read_text()
    if not changed:
        return text
    if key == "raster":
        return text.replace("31", "63").replace("+ 15)", "+ 31)")
    if key == "fare":
        return text.replace("* 7", "* 9")
    if key == "page":
        return text.replace("128", "192")
    assert key == "telemetry"
    return text.replace("1024", "1536")


def nearest(value, divisor):
    quotient, remainder = divmod(value, divisor)
    return quotient + (remainder * 2 >= divisor)


def record(case, row):
    x, y, z = row[:3]
    if case == "raster":
        rgb = [i & 255 for i in row]
        return (nearest(sum(a * b for a, b in zip(rgb, (77, 150, 29))), 256),)
    if case == "fare":
        return ((x & 4095) * (y & 1023) + (z & 511),)
    if module(case) == "page":
        return (((x & 65535) << 8 | (y & 255)) + (z & 15),)
    assert case == "telemetry"
    return (x & 4095) * (y & 255), ((z & 63) << 6) | (row[3] & 63)


def views(case, values, changed=False):
    v = values[0]
    if case == "raster":
        last = 63 if changed else 31
        code = nearest(v * last, 255)
        return code, nearest(code * 255, last)
    if case == "fare":
        fee = nearest(v * (9 if changed else 7), 100)
        return fee, v + fee
    if module(case) == "page":
        return divmod(v, 192 if changed else 128)
    assert case == "telemetry"
    return v // (1536 if changed else 1024), values[1] >> 4


def pack(rows):
    return [v for col in zip(*rows, strict=True) for v in col]


def reference(case, rows, changed=False):
    data = [record(case, row) for row in rows]
    if case == "partial" and data:
        data[-1] = (rows[-1][-1],)
    return [v for r in data for v in r] + pack([views(case, r, changed) for r in data])


def boundaries(case, top=TOP):
    w = width(case)
    values = (
        0,
        1,
        15,
        16,
        29,
        31,
        32,
        63,
        64,
        127,
        128,
        191,
        192,
        254,
        255,
        256,
        511,
        512,
        1023,
        1024,
        1535,
        1536,
        4095,
        4096,
        65535,
        65536,
        top - 1,
        top,
    )
    data = [(v,) * w for v in values]
    for j in range(w):
        data += [tuple(v if i == j else 0 for i in range(w)) for v in values]
    return data


def probes(case, top=TOP):
    yield []
    for row in boundaries(case, top):
        yield [row]
    if case == "raster":
        yield [(x, x, x) for x in range(256)]
    for n in (2, 3, 7, 8, 9, 15, 16, 17, 30, 31, 32, 33, 257, 1025):
        rng = Random(n + 23)
        yield [tuple(rng.randint(0, top) for _ in range(width(case))) for _ in range(n)]


def orders(case, n, seed):
    rng = Random(seed + 100000 * TASKS.index(module(case)) + n)
    block = min(n, max(8, n // 8))
    sample = [tuple(rng.getrandbits(64) for _ in range(width(case))) for _ in range(block)]
    size = n - int(case == "partial")
    rows = (sample * (size // block + 1))[:size]
    mixed = rng.sample(rows, len(rows))
    tail = [(0, 0, TOP)] if case == "partial" else []
    groups = sorted(rows, key=lambda row: record(case, row))
    return dict(zip(ORDERS, (rows + tail, mixed + tail, groups + tail), strict=True))
