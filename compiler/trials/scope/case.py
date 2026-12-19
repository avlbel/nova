"""Visible draft, client programs and deterministic assignment for bounded source access."""

from itertools import permutations
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.pick.case import compact as compact, digest as digest, STATEMENT
from trials.tasks import render

METHODS = ("tests", "full", "fold")
SEATS = {}
rng = Random(191226)
for block, order in enumerate(permutations("PTD")):
    assigned = list(METHODS)
    rng.shuffle(assigned)
    for i, method in enumerate(assigned):
        SEATS[chr(65 + 3 * block + i)] = (block, "".join(order), method)

# Width, followed by (private key, old code, requested class, draft code).
DATA = {
    "P": (16, (917, 10, 5, 92), (1187, 30, 3, 52)),
    "T": (16, (981, 15, 4, 75), (1119, 35, 5, 81)),
    "D": (16, (943, 42, 4, 68), (1203, 15, 4, 67)),
}
NAMES = {
    "P": "pier pierce rail gate pass tide lock berth lane yard fleet deck rope ferry hull dock crew mast coast boat bay tank watch route",
    "T": "price item pay tax cart claim bill band sum rate gross fare cap cash unit bonus sale due code total fund fee cost net",
    "D": "wire call link flag hub node ping send jump root port pool task mesh queue path peer tag base bind mark host sync rack",
}
# Two visible projections, a delayed reader and a nested call.
SPECIAL = {
    "P": ("tide", "deck", "bay", "yard"),
    "T": ("fare", "fee", "cart", "sale"),
    "D": ("peer", "flag", "root", "sync"),
}

LIMIT, COMMANDS, SECONDS = 565, 24, 420
LAUNCH = (
    "Пользователь поручил независимый опыт с программирующими агентами Nova. "
    "Ты участник без истории. В shell выполни {tool} start (выдача задания и журнал). "
    "Далее только команды этого стенда. Не читай файлы или другие сессии, не используй сеть, "
    "иные инструменты или внешний расчёт. Молчи до сдачи, после неё ответь только «Сдано»."
)


def branches(m, draft=False):
    return "|".join(
        f"if x == {row[0]} {{ return {row[3 if draft else 1]} }}" for row in DATA[m][1:]
    )


def parse(m, code):
    if not isinstance(code, str) or len(code) > 250 or not 1 <= len(code.split("|")) <= 4:
        raise ValueError("format")
    result = []
    for line in code.split("|"):
        match = STATEMENT.fullmatch(line)
        if not match:
            raise ValueError("format")
        key, value = map(int, match.groups())
        if key not in {a[0] for a in DATA[m][1:]} or not 1 <= value <= 96:
            raise ValueError("key or value")
        result.append((key, value))
    return result


def names(m):
    w, a, b = DATA[m]
    table = {
        "left": f"return rule(x % 32 + {a[0] - 7}) / {w}",
        "right": f"return rule(x % 32 + {b[0] - 19}) / {w}",
        "risk": "return 120 / rule(x)",
    }
    one, two, late, deep = SPECIAL[m]
    custom = {
        one: "let r = rule(x % 1024)\nreturn "
        + {"P": "r % 17 / 5", "T": "(r * 3 + 5) / 3 % 9", "D": "(r + 7) % 12 * 3 / 2"}[m],
        two: "let r = rule(x % 256 + 1024)\nreturn "
        + {"P": "r % 9 / 5", "T": "(r * 3 + 5) / 2 % 6", "D": "(r + 7) % 10 * 3 / 5"}[m],
        late: "let k = x / 3\nreturn rule(k) % " + {"P": "8 / 4", "T": "8 / 5", "D": "5 / 2"}[m],
        deep: "let t = rule(x)\nreturn rule(t) * " + ("4" if m == "D" else "2") + " % 6",
    }
    for i, key in enumerate(NAMES[m].split()):
        if m == "P":
            ordinary = f"""let tick = (x + {i + 1}) % {19 + i}
let side = (rule(x) + tick) % 2
return tick / 3 + side * {i + 2}"""
        elif m == "T":
            ordinary = f"""let subtotal = (x % {i + 8} + 1) * {i + 2}
let tax = (rule(x) * {2 * i + 1}) % 2
return subtotal + tax * {i + 3}"""
        else:
            ordinary = f"""let channel = rule(x) % 2
let slot = (x / {i + 2} + channel) % {i + 5}
return slot * {i + 3} + channel"""
        table[key] = custom.get(key, ordinary)
    return table


def module(m, code):
    return render(
        dict(
            rule="if x == 0 { return 0 }\n" + code.replace("|", "\n") + "\nreturn x % 97 + 1",
            **names(m),
        )
    )


def targets(m):
    w, a, b = DATA[m]
    return {"left": [7, a[1] // w, a[2]], "right": [19, b[1] // w, b[2]]}


def limits(m):
    return {
        k: 31
        if k in ("left", "right")
        else 63
        if k == "risk"
        else 4095
        if k == SPECIAL[m][2]
        else 2047
        for k in names(m)
    }


def contract(m):
    changes = targets(m)
    return dict(
        target="rule",
        checks=[
            dict(entry=k, lo=0, hi=min(2047, n), **({"change": changes[k]} if k in changes else {}))
            for k, n in limits(m).items()
        ],
    )


def body(m, k):
    return f"{m}.{k}\n{names(m)[k]}\n"


def prices(tokens):
    return {m: {k: tokens(body(m, k)) for k in names(m)} for m in DATA}
