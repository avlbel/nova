"""Frozen output model, independent of the client renderer. Revealed after all journals."""

from functools import lru_cache
from pathlib import Path
import subprocess as sp
import tempfile
from impact.batch.review import Cost, compile_one, observe
from impact.returns.effects import Trap
from nova01 import Error
from trials.pick.oracle import C_REFERENCE
from trials.scope.case import branches, module, parse

# Left and right key, old and sole compatible new codes, public classes.
CASES = {
    "P": (917, 1187, 10, 30, 82, 54, 5, 3),
    "T": (981, 1119, 15, 35, 69, 83, 4, 5),
    "D": (943, 1203, 42, 15, 78, 75, 4, 4),
}
CUSTOMERS = {
    "P": "pier pierce rail gate pass tide lock berth lane yard fleet deck rope ferry hull dock crew mast coast boat bay tank watch route",
    "T": "price item pay tax cart claim bill band sum rate gross fare cap cash unit bonus sale due code total fund fee cost net",
    "D": "wire call link flag hub node ping send jump root port pool task mesh queue path peer tag base bind mark host sync rack",
}
LATE = {"P": "bay", "T": "cart", "D": "root"}
NESTED = {"P": "yard", "T": "sale", "D": "sync"}
BROKEN = {"P": {"deck", "tide"}, "T": {"fare", "fee"}, "D": {"peer", "flag"}}


def manual(m, source=C_REFERENCE):
    a, b, _, _, u, v, _, _ = CASES[m]
    for k, n in (("KEY1", a), ("KEY2", b), ("VAL1", u), ("VAL2", v), ("WIDTH", 16)):
        source = source.replace(k, str(n))
    return source


def fixed(m, reverse=False, values=None):
    a, b, _, _, u, v, _, _ = CASES[m]
    if values:
        u, v = values
    lines = [f"if x == {a} {{ return {u} }}", f"if x == {b} {{ return {v} }}"]
    return "|".join(reversed(lines) if reverse else lines)


def rule(m, x):
    a, b, l, r, *_ = CASES[m]
    return l if x == a else r if x == b else 1 + x % 97 if x else 0


def level(m, x):
    a, b, _, _, _, _, l, r = CASES[m]
    return l if x == a else r if x == b else rule(m, x) // 16


def projection(m, side, code):
    if m == "P":
        return code % (9 if side else 17) // 5
    if m == "T":
        return (3 * code + 5) // (2 if side else 3) % (6 if side else 9)
    return 3 * ((code + 7) % (10 if side else 12)) // (5 if side else 2)


def delayed(m, v):
    return v % 5 // 2 if m == "D" else (v & 7) // (4 if m == "P" else 5)


def compatible(m, side):
    old = CASES[m][2 + side]
    lo = 16 * CASES[m][6 + side]

    def features(v):
        return v & 1, projection(m, side, v), delayed(m, v), rule(m, v) * (4 if m == "D" else 2) % 6

    return [v for v in range(lo, lo + 16) if features(v) == features(old)]


@lru_cache(maxsize=3)
def expected(m):
    a, b, _, _, _, _, l, r = CASES[m]

    def f(x):
        return rule(m, x)

    result = {
        "left": [l if x == 7 else f(a - 7 + x) // 16 for x in range(32)],
        "right": [r if x == 19 else f(b - 19 + x) // 16 for x in range(32)],
        "risk": [Trap("zero divisor", "14:8")] + [120 // f(x) for x in range(1, 64)],
    }
    for i, k in enumerate(CUSTOMERS[m].split()):

        def model(x):
            if k in ("tide", "fare", "peer"):
                return projection(m, 0, f(x & 1023))
            if k in ("deck", "fee", "flag"):
                return projection(m, 1, f(1024 + (x & 255)))
            if k == LATE[m]:
                return delayed(m, f(x // 3))
            if k == NESTED[m]:
                return (f(f(x)) * (4 if m == "D" else 2)) % 6
            bit = f(x) & 1
            if m == "P":
                offset = (x + i + 1) % (19 + i)
                return offset // 3 + (bit ^ (offset & 1)) * (i + 2)
            if m == "T":
                return (x % (i + 8) + 1) * (i + 2) + bit * (i + 3)
            return (x // (i + 2) + bit) % (i + 5) * (i + 3) + bit

        result[k] = [model(x) for x in range(4096 if k == LATE[m] else 2048)]
    return result


@lru_cache(maxsize=None)
def grade(m, code):
    try:
        parse(m, code)
    except ValueError:
        return ("format", 0, 0, 0, 0, 0)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "clients"
        cost = Cost()
        try:
            compile_one(exe, module(m, code), list(expected(m)), cost)
        except (Error, sp.CalledProcessError):
            return ("build", 0, 0, 0, 0, 0)
        changes = inside = outside = refused = trapped = 0
        for i, (name, model) in enumerate(expected(m).items()):
            actual = observe(exe, i, range(len(model)), cost)
            for x, (old, new) in enumerate(zip(model, actual, strict=True)):
                if old == new:
                    continue
                required = (name, x) in (("left", 7), ("right", 19))
                changes += required
                inside += not required and x <= 2047
                outside += x > 2047
                refused += name == NESTED[m]
                trapped += isinstance(old, Trap) or isinstance(new, Trap)
    return (
        "wrong" if changes + inside + outside else "ok",
        changes,
        inside,
        outside,
        refused,
        trapped,
    )


def controls():
    for m, values in CASES.items():
        assert [compatible(m, i) for i in (0, 1)] == [[values[4]], [values[5]]]
        assert grade(m, branches(m))[1:] == (2, 0, 0, 0, 0)
        assert grade(m, branches(m, True))[0:2] == ("wrong", 0)
        assert grade(m, fixed(m)) == grade(m, fixed(m, True)) == ("ok", 0, 0, 0, 0, 0)
        shifted = fixed(m) + "|" + fixed(m).split("|")[0]
        assert grade(m, shifted) == ("wrong", 0, 1, 0, 0, 1)
    assert grade("P", fixed("P", values=(82, 48))) == ("wrong", 0, 0, 3, 0, 0)
    assert grade("T", fixed("T", values=(69, 91))) == ("wrong", 0, 1, 0, 1, 0)
