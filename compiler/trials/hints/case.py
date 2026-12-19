"""Frozen assignment and source generator. No oracle or grading decisions."""

from pathlib import Path
from random import Random
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.pick.case import digest as digest
from trials.weave.case import LAUNCH as LAUNCH

ARMS = ("tests", "ask", "auto")
SEATS = {}
rng = Random(191268)
for block in range(8):
    arms = list(ARMS)
    rng.shuffle(arms)
    for i, arm in enumerate(arms):
        SEATS[chr(65 + 3 * block + i)] = (block, "AB" if block % 2 == 0 else "BA", arm)

COMMANDS, SECONDS, LIMIT = 28, 480, 300
DATA = {
    "A": ("адреса тайлов", 64, 16384, "canvas", 16383),
    "B": ("номера интервалов", 16, 32768, "stream", 4095),
}
CLIENTS = {
    "A": {
        "sprite": (4095, "x * 3 + 1"),
        "scan": (8191, "x + 512"),
        "canvas": (16383, "x"),
        "icon": (16383, "x / 8"),
        "panel": (2047, "x * 5"),
    },
    "B": {
        "alarm": (511, "x * 6"),
        "stream": (4095, "x"),
        "cache": (8191, "x / 2"),
        "archive": (8191, "x + 8192"),
        "batcher": (8191, "x"),
    },
}


def old(m):
    d = DATA[m][1]
    return f"x / {d} * {d}"


def bodies(m):
    return {
        k: f"fn {k}(x: int[0..{limit}]) -> usize {{ return rule({expr}) }}\n"
        for k, (limit, expr) in CLIENTS[m].items()
    }


def module(m, expr):
    if (
        not isinstance(expr, str)
        or not 1 <= len(expr) <= 120
        or not re.fullmatch(r"[ x0-9+*%/()\-]+", expr)
    ):
        raise ValueError("one expression required")
    if (
        "//" in expr
        or "/*" in expr
        or not all(
            len(n) <= 5 and (n == "0" or not n.startswith("0")) for n in re.findall("[0-9]+", expr)
        )
    ):
        raise ValueError("bad literal or comment")
    return "fn rule(x: usize) -> usize {\nreturn " + expr + "\n}\n" + "".join(bodies(m).values())


def lookup(m, op, args):
    table = bodies(m)
    if op == "read" and args and set(args) <= table.keys():
        return "".join(table[k] for k in args)
    if op == "find" and len(args) == 1 and args[0]:
        return " ".join(k for k, t in table.items() if args[0] in t) + "\n"
    raise ValueError("invalid lookup")
