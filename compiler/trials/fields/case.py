"""Two release trains. Each handout starts from the same upstream revision for all arms."""

from pathlib import Path
from random import Random
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.pick.case import digest as digest
from trials.tasks import render
from trials.weave.case import LAUNCH as LAUNCH

ARMS = ("tests", "full", "link")
SEATS = {}
rng = Random(191254)
for block in range(6):
    order = list(ARMS)
    rng.shuffle(order)
    for i, arm in enumerate(order):
        SEATS[chr(65 + 3 * block + i)] = (block, "AB"[block % 2], arm)

LIMIT, COMMANDS, SECONDS = 420, 40, 600
KEYS = {
    "A": "yard walk dash line zone beam bell task crew base meet help road star gold atom deck pole cloud rain east fish tree clock".split(),
    "B": "pink rose lilac mint four five sand leaf wind hill pine step tune jump sleep hilltop lamp coat warm dew hat boat tool patch".split(),
}
# Each special projection reads a particular digit. The remaining outputs depend on parity.
SLICES = {
    "A1": (("tree", 256, 16), ("crew", 16, 8), ("bell", 2, 4)),
    "A2": (("base", 256, 8), ("walk", 16, 4), ("bell", 2, 2)),
    "A3": (("task", 256, 4), ("gold", 16, 2), ("bell", 2, 2)),
    "B1": (("wind", 512, 8), ("mint", 32, 8), ("tool", 4, 4)),
    "B2": (("tune", 512, 4), ("leaf", 32, 4), ("tool", 4, 4)),
    "B3": (("dew", 512, 2), ("boat", 64, 2), ("tool", 4, 2)),
}
MODULES = tuple(SLICES)


def page(m):
    return int(m[1]) * 4096


def upstream(m):
    if m[1] == "1":
        return "x"
    prev = m[0] + str(int(m[1]) - 1)
    return f"{page(prev)} + x % 2" + "".join(f" + x / {d} % {n} * {d}" for _, d, n in SLICES[prev])


def draft(m):
    return f"{page(m)} + x % 2"


def formulas(m):
    (shown, d, n), (deep, b, w), (late, h, z) = SLICES[m]
    for i, k in enumerate(KEYS[m[0]]):
        if k == shown:
            yield k, f"let code = relay(x)\nreturn code / {d} % {n}"
        elif k == deep:
            yield k, f"let word = relay(x)\nreturn word / {b} % {w} + word / {b} % {w}"
        elif k == late:
            yield k, f"if x < 4096 {{ return 0 }}\nreturn relay(x % 4096) / {h} % {z}"
        else:
            g = i + 3
            var = ("word", "code", "p", "mark")[i % 4]
            projection = (
                f"{var} / 1 % 2",
                f"{var} % {2 * g} % 2",
                f"{var} * {2 * g + 1} % 2",
                f"{var} % 2",
            )[i % 4]
            rhs = f"{projection} * {g}"
            side = f"x % {g + 2}"
            result = f"{rhs} + {side}" if i % 3 else f"{side} + {rhs}"
            yield k, f"let {var} = relay(x)\nreturn {result}"


def bodies(m):
    common = dict(risk="return 7 / (x % 32) + rule(x) % 2", page="return rule(x) / 4096")
    if m[1] == "2":
        common.update(bridge="return rule(x)", relay="return bridge(x)")
    else:
        common.update(relay="return rule(x)")
    return dict(**common, **dict(formulas(m)))


def module(m, expr):
    if m not in MODULES or not isinstance(expr, str) or not 1 <= len(expr) <= 180:
        raise ValueError("length")
    if not re.fullmatch(r"[ x0-9+*%/()\-]+", expr) or "//" in expr or "/*" in expr:
        raise ValueError("alphabet")
    if not all(
        len(n) <= 5 and (n == "0" or not n.startswith("0")) for n in re.findall("[0-9]+", expr)
    ):
        raise ValueError("number")
    return render(dict(rule="return " + expr, **bodies(m)))


def contract(m):
    late = SLICES[m][2][0]
    return dict(
        target="rule",
        checks=[
            dict(entry="risk", lo=0, hi=31),
            *[
                dict(entry=k, lo=0, hi=8191 if k == late and m[1] == "3" else 4095)
                for k in KEYS[m[0]]
            ],
        ],
    )


def lookup(m, op, keys):
    table = bodies(m)
    if op == "read" and keys and set(keys) <= table.keys():
        return "".join(f"{k}\n{table[k]}\n" for k in keys)
    if op == "find" and len(keys) == 1 and keys[0]:
        return " ".join(k for k in KEYS[m[0]] if keys[0] in table[k]) + "\n"
    raise ValueError("lookup")
