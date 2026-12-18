"""Public controls, separate from the transfer corpus. Last field is the consumer."""
import csv
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.tasks import render

DIRECT = "return adjust(x)"
BASE = "return x % 32"
A = "if x % 521 >= 250 { return 7 }\n"
B = "if x % 521 <= 252 { return 9 }\n"
CASES = {
    "widen": ("if x % 512 < 199 { return 9 }\nreturn 4",
              "if x % 512 < 202 { return 9 }\nreturn 4", DIRECT),
    "remove": ("if x == 805 { return 8 }\nreturn 1", "return 1", "return adjust(x / 2) + 11"),
    "nested": tuple("let code = x % 511\nif code >= 173 {\n"
                    f"if code / 5 == 34 {{ return {n} }}\n}}\nreturn code" for n in (10, 11)) + (DIRECT,),
    "swap": (A+B+"return 0", B+A+"return 0", DIRECT),
    "islands": ("if x == 311 { return 1 }\nif x == 910 { return 2 }\nreturn 0",
                "if x == 311 { return 5 }\nif x == 910 { return 3 }\nreturn 0",
                "return adjust(x) % 4"),
    "equal": (BASE, "if x % 512 == 432 { return x % 32 + 0 }\n"+BASE, DIRECT),
    "masked": (BASE, "if x % 512 == 431 { return x % 32 + 4 }\n"+BASE, "return adjust(x) % 4"),
    "broad": (BASE, "if x == 901 { return 13 }\nreturn x % 32 + 0", DIRECT),
    "window": ("return 1", "if x >= 128 { return 5 }\nreturn 1",
               "if x == 901 { return adjust(x) }\nreturn adjust(x) % 4"),
    "helper": (BASE, "if x == 401 { return scale(x) }\n"+BASE, DIRECT),
    "mutable": (BASE, "var v = x % 32\nif x == 2 { v = 11 }\nreturn v", DIRECT),
    "divisor": ("return 1", "if 100 / ((x % 197) + 1) == 1 { return 2 }\nreturn 1", DIRECT),
}


def sources(name):
    old, new, consumer = CASES[name]

    def source(body):
        items = dict(adjust=body, view=consumer)
        if name == "helper":
            items["scale"] = "return x % 32 + 1"
        return render(items)

    return source(old), source(new), "view", "adjust"


def manifest():
    for name in CASES:
        a, b, _, _ = sources(name)
        yield dict(name=name, before=sha256(a.encode()).hexdigest(), after=sha256(b.encode()).hexdigest())


def reference(name, x, new):
    def value(y):
        low = y & 31
        if name == "widen":
            return 9 if (y & 511) <= 198 + 3*new else 4
        if name == "remove":
            return 8 if not new and y == 805 else 1
        if name == "nested":
            n = y % 511
            return 10 + new if n in (173, 174) else n
        if name == "swap":
            return 9 if y % 521 < 250 + 3*new else 7
        if name == "islands":
            return {311: 1 + 4*new, 910: 2 + new}.get(y, 0)
        if name == "equal":
            return low
        if name == "masked":
            return low + 4 * new * ((y & 511) == 431)
        if name == "broad":
            return 13 if new and y == 901 else low
        if name == "window":
            return 1 + 4 * new * (y > 127)
        if name == "helper":
            return low + new * (y == 401)
        if name == "mutable":
            return 11 if new and y == 2 else low
        if name == "divisor":
            return 1 + new * (50 <= y % 197 <= 99)
        raise ValueError(name)

    actual = x >> 1 if name == "remove" else x
    out = value(actual)
    if name == "remove":
        out += 11
    if name in ("masked", "islands") or (name == "window" and x != 901):
        out &= 3
    return value(x), out, actual


if __name__ == "__main__":
    writer = csv.DictWriter(sys.stdout, ["name", "before", "after"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest())
