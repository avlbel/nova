"""Frozen source pairs and separate formulas for target, result and ordered calls."""
import csv
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.tasks import render

CASES = {
    "alias": (317, "let v = core(x)\nlet alias = v\nreturn alias + v"),
    "fan": (137, "let v = core(x / 4)\nlet w = v * 3\nreturn w + v"),
    "denom": (239, "let v = core(x)\nreturn (v + 100) / v"),
    "cancel": (511, "let v = core(x)\nreturn v - v"),
    "wide": (917, "let v = core(x)\nreturn v + v"),
    "same": (317, "let v = core(x)\nreturn v + core(x)"),
    "reverse": (403, "let v = core(x / 2)\nreturn v * 100 + core(x)"),
    "second": (1237, "let v = core(x % 256)\nlet w = core(x)\nreturn w * 100 + v"),
    "outside": (4097, "let v = core(x % 128 + 3000)\nreturn v + core(4000 + x % 128)"),
    "firstmask": (503, "let v = core(x)\nreturn v / 16 + core(x / 2)"),
    "samecancel": (511, "let v = core(x)\nreturn v - core(x)"),
    "dependent": (357, "let v = core(x)\nreturn v + core(v)"),
    "third": (393, "let v = core(x)\nreturn v + core(x / 2) + core(x / 3)"),
    "control": (219, "let v = core(x)\nif v == 7 { return v }\nreturn v + v"),
    "unused": (444, "let v = core(x)\nreturn core(x / 2)"),
    "bounded": (227, "let v: int[0..32] = core(x)\nreturn v + v"),
}
NEGATIVE = {"dependent", "third", "control", "unused", "bounded"}


def sources(name):
    key, body = CASES[name]

    def source(n):
        base = "1 + x % 32" if name == "wide" and n == 8 else "x % 32 + 1"
        return render(dict(core=f"if x == {key} {{ return {n} }}\nreturn {base}", output=body))
    return source(7), source(8), "output", "core"


def manifest():
    for name in CASES:
        left, right, *_ = sources(name)
        yield dict(name=name, before=sha256(left.encode()).hexdigest(), after=sha256(right.encode()).hexdigest())


def reference(name, x, rev):
    def f(y):
        return 7 + rev if y == CASES[name][0] else (y & 31) + 1

    v = f(x)
    if name == "fan":
        return v, 4*f(x >> 2), (x >> 2,)
    if name == "reverse":
        return v, 100*f(x >> 1) + v, (x >> 1, x)
    if name == "second":
        return v, 100*v + f(x & 255), (x & 255, x)
    if name == "outside":
        a = 3000 + (x & 127)
        return v, f(a) + f(a+1000), (a, a+1000)
    if name == "firstmask":
        return v, (v >> 4) + f(x >> 1), (x, x >> 1)
    if name == "dependent":
        return v, v + f(v), (x, v)
    if name == "third":
        return v, v + f(x >> 1) + f(x // 3), (x, x >> 1, x // 3)
    if name == "unused":
        return v, f(x >> 1), (x, x >> 1)
    out = {"alias": 2*v, "denom": 1 + 100//v, "cancel": 0, "wide": 2*v,
           "same": 2*v, "samecancel": 0, "control": 7 if v == 7 else 2*v, "bounded": 2*v}
    return v, out[name], (x, x) if name in ("same", "samecancel") else (x,)


if __name__ == "__main__":
    writer = csv.DictWriter(sys.stdout, ["name", "before", "after"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest())
