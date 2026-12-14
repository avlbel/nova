def model(n, seed, width, legacy=False, trace=False):
    live, saved, needs = {}, {}, {}
    order = []
    active = set()
    r = seed
    h = 0
    for i in range(n):
        r = (r * 48271 + 1) % 2147483647
        op, a, b = r % 8, r // 8 % width, r // 65536 % width
        x = 0
        if legacy and op in (1, 4, 5, 7):
            pass
        elif op == 0 and a not in live or op == 1:
            if a in live:
                active.remove(live.pop(a))
                order.remove(a)
            x = i + 1
            needs[a] = live.get(b) if op == 1 else None
            live[a] = x
            active.add(x)
            order.insert(0 if op == 1 and i % 2 == 0 else len(order), a)
        elif op in (2, 3, 5):
            if op == 3:
                a = next((k for k in order if needs[k] not in active), None)
            if op == 5:
                key, ticket = saved.pop(b, (None, None))
                a = key if ticket in active else None
            if a in live:
                order.remove(a)
                x = live.pop(a)
                active.remove(x)
        elif op == 4:
            x = live.get(a, 0)
            saved[b] = (a, x)
        elif op == 6:
            x = live.get(a, 0)
        elif op == 7:
            ticket = saved.get(b, (None, 0))[1]
            x = ticket if ticket in active else 0
        if trace:
            print(i, op, a, b, x)
        h = (h * 65537 + x) % 1000000007
    return h
