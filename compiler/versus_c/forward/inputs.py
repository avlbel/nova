"""Generate little-endian inputs, oracle values and repetition counts."""
import hashlib
import random
import struct

from versus_c.forward.variants import FILTERS, TASKS
from versus_c.stream.measure import answer


def samples(task, n):
    rng = random.Random(2101 if task == "sign" else 2201)
    if task == "sign":
        return [rng.randrange(-1, 2) for _ in range(n)], "<i", lambda x: x > 0
    if task == "range":
        return [rng.randrange(-12, 13) for _ in range(n)], "<i", lambda x: x in range(7)
    if task == "wide":
        return [rng.randrange(16) for _ in range(n)], "<Q", lambda x: x in range(4, 11)
    rows = [(rng.randrange(16), rng.randrange(16)) for _ in range(n)]
    return rows, "<QQ", lambda row: row[0] > 3 and row[1] > 7


def inputs():
    for task, (_, n, width) in TASKS.items():
        if task in FILTERS:
            xs, fmt, test = samples(task, n)
            for order, rows in (("mixed", xs), ("grouped", sorted(xs)), ("short", xs[:33])):
                raw = b"".join(struct.pack(fmt, *x) if isinstance(x, tuple) else struct.pack(fmt, x)
                               for x in rows)
                yield task, order, len(rows), raw, sum(map(test, rows)), 30000 if order == "short" else 7
            continue
        small = 16 if task == "scratch" else 4096
        if not width:
            for order, length in (("full", n), ("short", small)):
                yield task, order, length, b"", answer(task, length), 5 if order == "full" else 300
            continue
        state = 61
        events = []
        for _ in range(n):
            state = (state * 1664525 + 1013904223) & 0xffffffff
            events.append(state)
        key = (lambda x: x % 2501 >= 1000) if width == 2 else (lambda x: x % 251 >= 100)
        for order, rows in (("mixed", events), ("short", events[:small]), ("grouped", sorted(events, key=key))):
            if width == 2:
                raw = b"".join(struct.pack("<QQ", (x >> 16) % 24, x % 2501) for x in rows)
            else:
                raw = struct.pack(f"<{len(rows)}Q", *rows)
            if task == "summary" and order == "grouped":
                keys = [x % 251 for x in rows]
                rolling = 0
                for k in keys:
                    rolling = (31 * rolling + k) % 1000003
                expected = max(keys) + sum(k >= 100 for k in keys) + rolling
            else:
                expected = answer(task, len(rows))
            yield task, order, len(rows), raw, expected, 150 if order == "short" else 5


def manifest(root=None):
    for task, order, n, raw, expected, reps in inputs():
        if root:
            (root / task / (order + ".bin")).write_bytes(raw)
        yield task, order, n, len(raw), hashlib.sha256(raw).hexdigest(), expected, reps
