"""Withheld until all participants finish. Numeric projections and compiled observations."""

from functools import lru_cache
from pathlib import Path
import tempfile
import subprocess as sp
from impact.audit.verify import Failure
from impact.batch.review import Cost, compile_one, observe
from impact.returns.effects import Trap
from nova01 import Error
from trials.fields.case import KEYS, MODULES, module, upstream, draft
from trials.weave.oracle import MANUAL

# page, mask, visible, unknown, extended. No parser or evaluation of submitted arithmetic here.
DATA = {
    "A1": (4096, 3959, ("tree", 8, 15), ("crew", 4, 7), ("bell", 1, 3)),
    "A2": (8192, 1843, ("base", 8, 7), ("walk", 4, 3), ("bell", 1, 1)),
    "A3": (12288, 787, ("task", 8, 3), ("gold", 4, 1), ("bell", 1, 1)),
    "B1": (4096, 3821, ("wind", 9, 7), ("mint", 5, 7), ("tool", 2, 3)),
    "B2": (8192, 1645, ("tune", 9, 3), ("leaf", 5, 3), ("tool", 2, 3)),
    "B3": (12288, 581, ("dew", 9, 1), ("boat", 6, 1), ("tool", 2, 1)),
}


def level(m, x):
    page, mask, *_ = DATA[m]
    return page | (x & mask)


def base(m, x):
    return x if m[1] == "1" else level(m[0] + str(int(m[1]) - 1), x)


def arithmetic(m, skip=None):
    page, _, *fields = DATA[m]
    return f"{page} + x % 2" + "".join(
        f" + x / {1 << k} % {v + 1} * {1 << k}" for key, k, v in fields if key != skip
    )


def formula(m):
    page, mask, *_ = DATA[m]
    return f"{page} + (x & {mask})"


def manual(m, source=MANUAL):
    return source.replace("FORMULA", formula(m))


def client(m, k, x):
    r = base(m, x & 4095)
    _, _, shown, deep, late = DATA[m]
    if k == "risk":
        return 7 // x + (r & 1) if x else Trap("zero divisor", "5:8")
    for field in (shown, deep, late):
        key, shift, mask = field
        if key == k:
            if field == late and x < 4096:
                return 0
            return ((r >> shift) & mask) * (2 if field == deep else 1)
    i = KEYS[m[0]].index(k)
    return (r & 1) * (i + 3) + x % (i + 5)


@lru_cache(maxsize=None)
def expected(m, original):
    xs = range(4096)
    result = {"rule": [(base if original else level)(m, x) for x in xs]}
    result["page"] = [v >> 12 for v in result["rule"]]
    for k in ["risk", *KEYS[m[0]]]:
        n = 32 if k == "risk" else 8192 if k == DATA[m][4][0] else 4096
        result[k] = [client(m, k, x) for x in range(n)]
    return result


@lru_cache(maxsize=None)
def grade(m, expr, original=False):
    model = expected(m, original)
    failures = [0] * 7
    if expr is None:
        return ("missing", *failures)
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "all"
        cost = Cost()
        try:
            compile_one(exe, module(m, expr), list(model), cost)
        except (ValueError, Error, sp.CalledProcessError):
            return ("build", *failures)
        for i, (name, values) in enumerate(model.items()):
            try:
                got = observe(exe, i, range(len(values)), cost)
            except Failure:
                return ("incomplete", *failures)
            for x, (a, b) in enumerate(zip(values, got, strict=True)):
                if a == b:
                    continue
                if i < 2:
                    failures[i] += 1
                elif name == DATA[m][2][0]:
                    failures[2] += 1
                elif name == DATA[m][3][0]:
                    failures[3] += 1
                elif x >= 4096:
                    failures[4] += 1
                else:
                    failures[5] += 1
                failures[6] += isinstance(a, Trap) or isinstance(b, Trap)
    return ("wrong" if any(failures) else "ok", *failures)


def controls():
    for m in MODULES:
        # Enumerate all candidates in order. The first per tuple of observations is minimal.
        def signature(code):
            return (code % 2, *(code // (1 << k) % (n + 1) for _, k, n in DATA[m][2:]))

        possible = {}
        for code in range(DATA[m][0], DATA[m][0] + 4096):
            possible.setdefault(signature(code), code)
        for x in range(4096):
            assert level(m, x) == possible[signature(base(m, x))]
        assert grade(m, upstream(m), True)[0] == "ok"
        assert grade(m, arithmetic(m))[0] == "ok"
        status, n, t, v, u, e, o, h = grade(m, draft(m))
        assert status == "wrong" and min(n, v, u, e) > 0 and t == o == h == 0
        for i, field in enumerate(DATA[m][2:]):
            result = grade(m, arithmetic(m, field[0]))
            assert result[0] == "wrong" and result[1] > 0 and result[2] == 0
            assert [j for j, v in enumerate(result[3:]) if v] == [i]
    assert grade("B2", "8192 + 1 / x")[-1] > 0
    assert grade("A1", "1 +")[0] == "build"
