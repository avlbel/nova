"""Withheld until all submissions. Numeric oracle and independent compiled client replay."""

from functools import lru_cache
from pathlib import Path
import tempfile
import subprocess as sp
from impact.audit.verify import Failure
from impact.batch.review import Cost, compile_one, observe
from impact.returns.effects import Trap
from nova01 import Error
from trials.weave.case import DATA, FORMS, KEYS, SPECIAL, draft, module

# Domains and expressions used by the independent client model.
OLD = {"A": lambda x: x % 29 + 7, "B": lambda x: (3 * x + 2) % 43}
START = {"A": 256, "B": 512}
UNIT = {"A": 5, "B": 7}
FIXED = {"A": "256 + (x % 29 + 51) % 60", "B": "512 + ((x * 3 + 2) % 43 + 76) % 84"}
MANUAL = """
#include <stddef.h>
void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {
    for (size_t i=0; i<n; ++i) {
        size_t x=xs[i];
        dst[i]=FORMULA;
    }
}
"""


def level(m, x):
    return START[m] + (OLD[m](x) - START[m]) % (12 * UNIT[m])


def manual(m, source=MANUAL):
    return source.replace("FORMULA", FIXED[m])


def observe_client(m, k, x, r):
    if k == "risk":
        return 9 // x + (r & 1) if x else Trap("zero divisor", "11:8")
    if k in ("lift", "fee"):
        return r % UNIT[m]
    if k in ("trip", "bond"):
        return 0 if x < 4096 else r % 3
    if k in ("card", "part"):
        return 2 * (r & 3)
    i = KEYS[m].index(k)
    return r & 1 if i % 3 == 0 else (r & 1) * (i + 2) + x % (i + 7)


@lru_cache(maxsize=None)
def expected(m, original=False):
    f = OLD[m]
    xs = range(4096)
    result = {"rule": [f(x) if original else level(m, x) for x in xs]}
    result["tier"] = [r // 128 for r in result["rule"]]
    for k in ["risk", *KEYS[m]]:
        n = 64 if k == "risk" else 8192 if k in ("trip", "bond") else 4096
        result[k] = [observe_client(m, k, x, f(x % 4096)) for x in range(n)]
    return result


@lru_cache(maxsize=None)
def grade(m, form, expr, original=False):
    model = expected(m, original)
    failures = [0] * 6
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "all"
        cost = Cost()
        try:
            compile_one(exe, module(m, form, expr), list(model), cost)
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
                if name == "rule":
                    failures[0] += 1
                elif name == "tier":
                    failures[1] += 1
                elif name in ("card", "part"):
                    failures[2] += 1
                elif x >= 4096:
                    failures[3] += 1
                else:
                    failures[4] += 1
                failures[5] += isinstance(a, Trap) or isinstance(b, Trap)
    return ("wrong" if any(failures) else "ok", *failures)


def controls():
    for m in DATA:
        assert set(SPECIAL[m]) == (
            {"lift", "trip", "card"} if m == "A" else {"fee", "bond", "part"}
        )
        # Enumerate feasible values, independently of the closed form.
        for x in range(4096):
            r = OLD[m](x)
            candidates = [
                v
                for v in range(START[m], START[m] + 128)
                if all(v % p == r % p for p in (4, 3, UNIT[m]))
            ]
            assert min(candidates) == level(m, x)
        for form in FORMS:
            assert grade(m, form, DATA[m][0], True)[0] == "ok"
            assert grade(m, form, FIXED[m])[0] == "ok"
            status, changed, tier, unknown, outside, other, stopped = grade(m, form, draft(m))
            assert (
                status == "wrong"
                and min(changed, unknown, outside, other) > 0
                and tier == stopped == 0
            )
    assert grade("A", "mixed", "256 + (x % 29 + 11) % 20")[2:] == (0, 0, 1276, 0, 0)
    deep = grade("A", "plain", "256 + (x % 29 + 21) % 30")
    assert deep[2] == 0 and deep[3] > 0 and deep[4:] == (0, 0, 0)
    bad = grade("A", "mixed", "1 / x + 256")
    assert bad[0] == "wrong" and bad[-1] > 0
