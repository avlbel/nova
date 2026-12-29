"""Independent state and identity models. Hidden only until the live trial ends."""
from itertools import product
from random import Random

from cards import config

FIELDS = ("balance ceiling spent credited refunded fees day_spent daily days high low "
          "accepted errors streak longest last frozen closed held ticket issued remaining expirations").split()


def wallet(initial, events, block, fault=""):
    # Absolute last valid event, instead of a countdown in the library.
    lifetime, daily = config("W", block)
    if fault == "old_base":
        lifetime = 3
    if fault == "old_limit":
        daily = 500
    cash = low = high = initial
    spent = funded = refunded = fees = today = days = 0
    success = errors = streak = longest = last = frozen = closed = 0
    held = ticket = serial = expires = expired = left = 0
    for now, (op, x) in enumerate(events, 1):
        if held and now > expires:
            held = ticket = 0
            expired += 1
        free = cash - held
        can = max(0, daily - today)
        last = 0
        if closed:
            last = 1
        elif op == 0:
            last = 2 if not x else 3 if cash+x > 10000 else 0
            if not last:
                cash += x
                funded += x
        elif op in (1, 8):
            last = (11 if op == 8 and held else 4 if frozen else 2 if not x
                    else 5 if x > free else 6 if x > can else 0)
            if not last:
                if op == 8:
                    serial += 1
                    held, ticket = x, serial
                    extra = 2 if x >= (101 if fault == "strict" else 100) else 0
                    expires = now + lifetime + (0 if fault == "short" else extra)
                else:
                    cash -= x
                    spent += x
                    today += x
        elif op == 2:
            last = 2 if not x else 7 if x > spent-refunded else 3 if cash+x > 10000 else 0
            if not last:
                cash += x
                refunded += x
        elif op == 3:
            last = 2 if not x else 5 if x > free else 0
            if not last:
                cash -= x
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
            if cash:
                last = 9
            else:
                closed = 1
        elif op in (9, 10):
            last = (12 if not ticket or ticket != x else 4 if op == 9 and frozen
                    else 6 if op == 9 and held > can else 0)
            if not last:
                if op == 9:
                    cash -= held
                    spent += held
                    today += held
                held = ticket = 0
        elif op == 11:
            last = 12 if not ticket else 2 if not x else 13 if x > held else 0
            if fault == "frozen" and frozen:
                last = 4
            if not last:
                held -= x
                if not held:
                    ticket = 0
                elif fault == "reset":
                    expires = now + lifetime
        else:
            last = 10
        if last:
            errors += 1
            streak = 0
        else:
            success += 1
            streak += 1
            longest = max(longest, streak)
            low = min(low, cash)
            high = max(high, cash)
        left = expires - now if ticket else 0
        assert success + errors == now and 0 <= held <= cash <= 10000
        assert initial + funded == cash + spent - refunded + fees
        assert bool(held) == bool(ticket) and left >= 0
    return (cash, 10000, spent, funded, refunded, fees, today, daily, days,
            high, low, success, errors, streak, longest, last, frozen, closed,
            held, ticket, serial, left, expired)


def queue(n, seed, width, block, fault=""):
    # A key maps to the currently live id. Job identities never return.
    selector, mult = config("Q", block)
    if fault == "old_key":
        selector = 0
    if fault == "old_hash":
        mult = 65537
    keys = {}
    ready_if_absent = {}
    order = []
    saved = {}
    value = 0

    def remove(key):
        if key not in keys:
            return 0
        ident = keys.pop(key)
        del ready_if_absent[ident]
        order.remove(key)
        return ident

    def ready(ident):
        return ident in ready_if_absent and ready_if_absent[ident] not in ready_if_absent

    for i in range(n):
        seed = (seed * 48271 + 1) % 2147483647
        op, a, b = seed % 8, (seed // 8) % width, (seed // 65536) % width
        result = 0
        if op == 1 or (op == 0 and a not in keys):
            remove(a)
            result = i + 1
            ready_if_absent[result] = keys.get(b) if op == 1 else None
            keys[a] = result
            order.insert(0 if op == 1 and not i % 2 else len(order), a)
        elif op == 2:
            result = remove(a)
        elif op == 3:
            key = next((k for k in order if ready(keys[k])), None)
            result = remove(key)
        elif op == 4:
            result = keys.get(a, 0)
            saved[b] = a, result
        elif op == 5:
            key, ident = saved.pop(b, (None, 0))
            if keys.get(key) == ident and (fault != "blocked5" or ready(ident)):
                result = remove(key)
        elif op == 6:
            key = (a, b, (a+b) % width, (a+1) % width)[selector]
            ident = keys.get(key)
            if ident and (fault == "blocked6" or ready(ident)):
                result = ident
                if fault != "no_move":
                    order.remove(key)
                    order.append(key)
        elif op == 7:
            key, ident = saved.get(b, (None, 0))
            if fault == "rebind":
                ident = keys.get(key, 0)
            if keys.get(key) == ident and (fault == "blocked7" or ready(ident)):
                result = ident
        value = (value * mult + result) % 1000000007
    return (value,)


def wallet_probes():
    for initial in (0, 100, 999, 10000):
        yield initial, ()
        for op, x in product(range(13), (0, 1, 99, 100, 101, 501, 10001)):
            yield initial, ((op, x),)
    for held in (1, 99, 100, 101, 221):
        for part in (0, 1, held-1, held, held+1):
            for delay in range(9):
                first = ((8, held),) + ((12, 0),)*delay
                for extra in ((), ((6, 0),), ((4, 0),)):
                    prefix = first + extra + ((11, part),)
                    yield 600, prefix
                    for tail in (((9, 1),), ((8, 100), (10, 2)), ((11, held-part+1),)):
                        yield 600, prefix + tail
    yield 0, ((7, 0), (11, 0))
    yield 100, ((8, 100), (6, 0), (11, 100))
    rng = Random(29113)
    for i in range(100):
        initial = rng.randrange(10001)
        ops = []
        for j in range(1, 49):
            op = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 8, 8, 9, 10, 11, 11, 12))
            x = rng.choice((0, 1, 2, 3, 99, 100, 101, 10001, rng.randrange(1, 450)))
            ops.append((op, x))
            yield initial, tuple(ops)


def queue_probes():
    for n, seed, width in product(range(81), (0, 1, 31, 2468, 2147483646), (1, 2, 3, 7, 32, 4096)):
        yield n, seed, width
    rng = Random(29114)
    for _ in range(270):
        yield rng.randint(81, 4600), rng.randrange(2147483647), rng.choice((1, 3, 5, 13, 61, 521, 4096))
    for width in (1, 7, 4096):
        yield 16384, 10007, width


def long_wallet(group):
    rng = Random(29111 + group)
    for _ in range(4096):
        initial = rng.randrange(100, 2001)
        events = []
        for j in range(64):
            if group:
                op = rng.choice((0, 1, 4, 5, 6, 8, 8, 8, 8, 9, 10, 11, 11, 11))
            else:
                op = rng.randrange(12)
            x = rng.randrange(1, 241) if op not in (9, 10) else rng.randrange(1, 6)
            events.append((op, x))
        yield initial, tuple(events)


def cases(task, part):
    if part == "probe":
        return wallet_probes() if task == "W" else queue_probes()
    if part == "churn":
        assert task == "Q"
        return iter(((5000000, 2147483646, 7), (5000000, 0, 1)))
    i = ("short", "wide").index(part)
    if task == "W":
        return long_wallet(i)
    return iter(((524288, 271828 if not i else 314159, 32 if not i else 4096),))


def test_mutations():
    for task, bugs in (("W", ("short", "strict", "frozen", "reset", "old_base", "old_limit")),
                       ("Q", ("no_move", "blocked5", "blocked6", "blocked7", "rebind", "old_key", "old_hash"))):
        model = wallet if task == "W" else queue
        rows = list(cases(task, "probe"))
        assert len(rows) == len(set(rows)) or task == "W"
        for block in range(6):
            expected = [model(*item, block) for item in rows]
            results = {}
            for fault in bugs:
                # A witness is enough. Never drop failed controls.
                witness = next((i for i, item in enumerate(rows)
                                if model(*item, block, fault) != expected[i]), None)
                results[fault] = witness
            print(task, block, len(rows), len(set(rows)), results, flush=True)
            assert all(i is not None for i in results.values())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    test_mutations()
