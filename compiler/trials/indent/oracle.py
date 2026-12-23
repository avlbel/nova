"""Domain enumeration. Each character is one event, earliest first."""

DOMAIN = 74898


def cases():
    for length in range(6):
        for p in range(8**length):
            for flag in (0, 1):
                yield p, length, flag


def answer(k, p, n, on):
    credit = 0
    prev = None
    run = []
    basket = []
    for i in range(n):
        d = (p >> (3 * i)) & 7
        if k == "A":
            if on:
                credit += (0, 1, 1, 1, 1, 3, 3, 3)[d]
                on = d in (1, 2, 3, 4, 5)
            elif d == 4:
                credit = max(0, credit - 1)
            else:
                on = d in (5, 6, 7)
        if k == "B":
            if not on:
                on = d == 1
            elif 0 < d < 7:
                run.append(d)
            else:
                if d == 7:
                    if not run:
                        on = False
                    if len(run) > 1:
                        credit += 2
                credit += len(run)
                run.clear()
        if k == "C":
            if d in (0, 7):
                prev = None
                on = bool(d)
            elif on and d == 6:
                pass
            elif on and prev is not None and d == 3:
                basket.pop()
                prev = None
            else:
                prev = max(1, d - 2) if on else d
                basket.append(prev)
        if k == "D":
            if d == 7:
                on = not on
            elif d == 0:
                prev = None
            elif d == 6:
                if not on or prev is None:
                    credit = 0
                else:
                    credit += prev
                    on = False
                prev = None
            elif prev is None:
                prev = d
            elif not on:
                credit += d
                prev = None
            elif d >= prev:
                credit += d + prev
                prev = None
            else:
                prev = d
    if k == "D" and not on and prev:
        credit += prev
    return credit + sum(basket) + len(run)


def vector(k):
    return bytes(answer(k, *case) for case in cases())


def fixes(k):
    if k == "A":
        return [
            ("if d == 7", "if d >= 6"),
            (
                "if d >= 5 {\n                    open",
                """if d == 4 && score > 0 { score = score - 1 }
                if d >= 5 {
                    open""",
            ),
        ]
    if k == "B":
        return [
            ("active = false", "active = run > 0"),
            (
                "if run > 0 {",
                """if run >= 2 { sum = sum + 2 }
                if run > 0 {""",
            ),
        ]
    if k == "C":
        return [
            ("var sale = live", "var sale = live\n    var old: usize = 0"),
            ("sale = true", "sale = true\n            old = 0"),
            ("sale = false", "sale = false\n                old = 0"),
            (
                "if d > 2 {",
                """if d == 3 && old != 0 {
                        total = total - old
                        old = 0
                        continue
                    }
                    if d > 2 {""",
            ),
            (
                "total = total + (d - 2)",
                "old = d - 2\n                        total = total + old",
            ),
            (
                "total = total + 1",
                "old = 1\n                        total = total + old",
            ),
        ]
    return [
        (
            "total = 0\n                    pending",
            """if strict && pending > 0 {
                        total = total + pending
                        strict = false
                    } else {
                        total = 0
                    }
                    pending""",
        ),
        (
            "total = total + pending + d",
            """if d < pending {
                            pending = d
                            continue
                        }
                        total = total + pending + d""",
        ),
    ]


def examples(task, original):
    target = original
    for old, new in fixes(task):
        assert target.count(old) == 1
        target = target.replace(old, new)
    error = {
        "A": ("d == 4 &&", "d == 3 &&"),
        "B": ("run >= 2", "run > 2"),
        "C": ("if d == 6 { continue }", "if d == 6 { old = 0\n continue }"),
        "D": ("if d < pending", "if d <= pending"),
    }[task]
    return original, target, target.replace(*error)
