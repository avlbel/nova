"""Two equivalent forms of each customer network. Public expressions are Nova, not Python."""

from itertools import product
from pathlib import Path
from random import Random
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.pick.case import compact as compact, digest as digest
from trials.tasks import render

FORMS = ("plain", "mixed")
ARMS = ("tests", "fold")
METHODS = tuple(f + "_" + a for f, a in product(FORMS, ARMS))
SEATS = {}
rng = Random(191228)
for block in range(4):
    assigned = list(METHODS)
    rng.shuffle(assigned)
    for i, method in enumerate(assigned):
        SEATS[chr(65 + 4 * block + i)] = (block, "AB" if block % 2 == 0 else "BA", method)

DATA = {"A": ("x % 29 + 7", 256), "B": ("(x * 3 + 2) % 43", 512)}
KEYS = {
    "A": "area desk gate dock pier mast trip rail port hall tide shed seat lane yard room lift loft beam book bell card stop tram".split(),
    "B": "paid note plan item cart sale bill fee part cash voided net due tax unit rent rate deal mark bulk fare till bond pack".split(),
}
SPECIAL = {"A": ("lift", "trip", "card"), "B": ("fee", "bond", "part")}
# Gain, followed by equivalent alternate ways to calculate parity.
GAINS = (11, 6, 9, 13, 7, 17, 5, 21, 15, 12, 23, 14, 26, 3, 18, 8, 19, 10, 16, 20, 25, 24, 27, 22)
LIMIT, COMMANDS, SECONDS = 380, 26, 420
LAUNCH = (
    "Пользователь поручил независимый опыт с программирующими агентами Nova. "
    "Ты участник без истории. В shell выполни {tool} start (выдача задания и журнал). "
    "Далее только команды этого стенда. Не читай файлы или другие сессии, не используй сеть, "
    "иные инструменты или внешний расчёт. Молчи до сдачи, после неё ответь только «Сдано»."
)


def parse(m, expr):
    # Finite expression grammar. The actual syntax and type check belong to Nova.
    if m not in DATA or not isinstance(expr, str) or not 1 <= len(expr) <= 120:
        raise ValueError("length")
    if not re.fullmatch(r"[ x0-9+*%/()\-]+", expr) or "//" in expr or "/*" in expr:
        raise ValueError("alphabet")
    if not all(
        len(n) <= 4 and (n == "0" or not n.startswith("0")) for n in re.findall("[0-9]+", expr)
    ):
        raise ValueError("number")


def draft(m):
    old, start = DATA[m]
    return f"{start} + ({old}) % 2"


def formulas(m, form):
    visible, late, deep = SPECIAL[m]
    for i, k in enumerate(KEYS[m]):
        g = GAINS[i if m == "A" else 23 - i]
        if k == late:
            yield k, "if x < 4096 { return 0 }\nreturn relay(x % 4096) % 3"
        elif k == deep:
            yield k, "let q = relay(x)\nreturn q % 4 + q % 4"
        elif k == visible:
            p = 5 if m == "A" else 7
            yield k, f"let code = relay(x)\nreturn code * {g} % {g * p} / {g}"
        elif i % 3 == 0:
            if form == "plain":
                yield k, "let lane = relay(x)\nreturn lane % 2"
            else:
                gain = (3, 5, 7, 9, 15, 17, 19, 25)[i // 3]
                yield k, f"let code = relay(x)\nreturn code * {gain} % {2 * gain} / {gain}"
        elif form == "plain":
            yield k, f"let lane = relay(x)\nreturn (lane * 3 % 6 / 3) * {i + 2} + x % {i + 7}"
        else:
            # Each variant has exactly the same output for all reachable codes.
            v = ("code", "lane", "unit", "q")[i % 4]
            projection = (
                f"{v} * {g} % {2 * g} / {g}",
                f"({v} + {2 * g}) % 2",
                f"{v} % {2 * g} % 2",
                f"({v} * {2 * g + 1}) % 2",
                f"{v} % 2",
            )[i % 5]
            scale = f"({projection}) * {i + 2}"
            side = f"x % {i + 7}"
            value = f"{scale} + {side}" if i % 2 else f"{side} + {scale}"
            yield k, f"let {v} = relay(x)\nreturn {value}"


def names(m, form):
    assert form in FORMS
    return dict(
        relay="return rule(x)",
        tier="return relay(x) / 128",
        risk="return 9 / (x % 64) + rule(x) % 2",
        **dict(formulas(m, form)),
    )


def module(m, form, expr):
    parse(m, expr)
    return render(dict(rule="return " + expr, **names(m, form)))


def contract(m):
    # tier is checked at one point here, all keys in the independent grader.
    return dict(
        target="rule",
        checks=[
            dict(entry="tier", lo=0, hi=0, change=[0, 0, DATA[m][1] // 128]),
            dict(entry="risk", lo=0, hi=63),
            *[dict(entry=k, lo=0, hi=4095) for k in KEYS[m]],
        ],
    )


def lookup(m, form, op, keys):
    table = names(m, form)
    if op == "read" and keys and set(keys) <= table.keys():
        return "".join(f"{m}.{k}\n{table[k]}\n" for k in keys)
    if op == "find" and len(keys) == 1 and keys[0]:
        return " ".join(k for k in KEYS[m] if keys[0] in table[k]) + "\n"
    raise ValueError("lookup")
