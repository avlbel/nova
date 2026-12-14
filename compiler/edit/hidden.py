"""Independent state model. Each case checks every metric after a trace."""
import ctypes
import difflib
import random
import tempfile
from pathlib import Path

import tiktoken
from build import build, read


def oracle(initial, ops):
    bal = low = high = initial
    daily = 500
    spent = credit = refunded = fees = today = days = 0
    ok = errors = streak = longest = last = frozen = closed = 0
    held = ticket = serial = expired = deadline = 0
    for step, (op, x) in enumerate(ops):
        if held and step >= deadline:
            held = ticket = 0
            expired += 1
        free = bal - held
        left = max(0, daily - today)
        last = 0
        if closed:
            last = 1
        elif op == 0:
            last = 2 if not x else 3 if bal+x > 10000 else 0
            if not last:
                bal += x
                credit += x
        elif op in (1, 8):
            if op == 8 and held:
                last = 11
            elif frozen:
                last = 4
            elif not x:
                last = 2
            elif x > free:
                last = 5
            elif x > left:
                last = 6
            elif op == 8:
                serial += 1
                held, ticket, deadline = x, serial, step + 4
            else:
                bal -= x
                today += x
                spent += x
        elif op == 2:
            last = 2 if not x else 7 if x > spent-refunded else 3 if bal+x > 10000 else 0
            if not last:
                bal += x
                refunded += x
        elif op == 3:
            last = 2 if not x else 5 if x > free else 0
            if not last:
                bal -= x
                fees += x
        elif op == 4:
            if x > 10000:
                last = 8
            else:
                daily = x
        elif op == 5:
            today = 0
            days += 1
        elif op == 6:
            frozen ^= 1
        elif op == 7:
            if bal:
                last = 9
            else:
                closed = 1
        elif op in (9, 10):
            if not held or x != ticket:
                last = 12
            elif op == 9 and frozen:
                last = 4
            elif op == 9 and held > left:
                last = 6
            else:
                if op == 9:
                    spent += held
                    today += held
                    bal -= held
                held = ticket = 0
        else:
            last = 10
        if last:
            errors += 1
            streak = 0
        else:
            ok += 1
            streak += 1
            longest = max(longest, streak)
            low = min(low, bal)
            high = max(high, bal)
    free, left = bal-held, max(0, daily-today)
    return [bal, 10000, spent, credit, refunded, fees, today, daily, days,
            high, low, ok, errors, streak, longest, last, frozen, closed,
            free, left, 0 if frozen or closed else min(free, left),
            spent-refunded, held, ticket, expired]


def cases():
    rng = random.Random(913)
    old = [(0, []), (0, [(7, 0), (0, 100)])]
    new = []
    for group, codes in [(old, list(range(8))+[11]), (new, list(range(12))+[8, 8, 9, 10])]:
        for _ in range(100):
            ops = [(rng.choice(codes), rng.choice([0, 1, 2, 3, 10, 70, 499, 501, 10001]))
                   for _ in range(rng.randint(1, 18))]
            if group is new:
                ops.insert(0, (8, 40))
            group.append((rng.choice([0, 50, 500, 9999]), ops))
    for delay in range(6):
        for op in [8, 9, 10]:
            for filler in [(11, 0), (0, 1), (6, 0), (5, 0)]:
                new.append((200, [(8, 80)] + [filler]*delay + [(op, 1)]))
    for seq in [
        [(8, 40), (10, 1), (8, 50), (9, 1), (9, 2)],
        [(8, 25), (4, 10), (9, 1), (10, 1)],
        [(8, 80), (6, 0), (9, 1), (10, 1)],
        [(8, 90), (3, 11), (1, 10), (9, 1), (7, 0), (8, 1)],
        [(8, 15), (9, 1), (2, 10), (8, 40), (10, 2)],
        [(8, 40), (9, 0), (9, 2), (9, 3), (8, 80), (9, 1), (9, 2)],
    ]:
        new.extend((100, seq[:j]) for j in range(1, len(seq)+1))
    return old, new


def run():
    old, new = cases()
    enc = tiktoken.get_encoding('o200k_base')
    print('sample read added removed old_failed new_failed')
    for src in sorted(Path('solutions').glob('*/*')):
        before = (Path('base') / src.name).read_text()
        after = src.read_text()
        diff = list(difflib.unified_diff(before.splitlines(True), after.splitlines(True), n=0))[2:]
        def tokens(prefix):
            return len(enc.encode(''.join(line[1:] for line in diff if line.startswith(prefix))))
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/'trial.so'
            build(src, target, old+new)
            lib = ctypes.CDLL(str(target))
            fail = [0, 0]
            for k, case in enumerate(old+new):
                got = read(lib, k, src.suffix == '.nova')
                if got != oracle(*case):
                    fail[int(k >= len(old))] += 1
        print(src.parent.name, len(enc.encode(before)), tokens('+'), tokens('-'), *fail, flush=True)
    print('cases', len(old), len(new))


if __name__ == '__main__':
    run()
