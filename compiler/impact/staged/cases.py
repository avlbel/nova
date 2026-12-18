"""Open controls. Generate source pairs separately from the numerical oracle."""
import csv
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.returns.effects import MAX
from trials.tasks import render


@dataclass(frozen=True)
class Case:
    body: str
    keys: tuple
    noise: tuple = ()


ADD = "let a = core(x)\nreturn a + core(x / 2)"
MASK = "let a = core(x)\nreturn a / 16 + core(x / 2)"
CASES = {
    "early": Case(ADD, (560,), ((500, 520),)),
    "late": Case(ADD, (560,), ((500, 540),)),
    "tail": Case(ADD, (560,), ((600, 700),)),
    "middle": Case(ADD, (560,), ((500, 522), (600, 700))),
    "absent": Case(ADD, (), ((500, 540),)),
    "pair": Case(MASK, (560, 1120), ((500, 522),)),
    "triple": Case(MASK, (1600, 1700, 1800), ((1000, 1040),)),
    "masked": Case(MASK, (561,), ((500, 519),)),
    "dense": Case(ADD, tuple(range(515, 527)), ((400, 420),)),
    "shared": Case("let v = core(x / 16)\nreturn v * 50 + core(x)", (1097,), ((950, 970),)),
    "outside": Case("let v = core(x % 128 + 5000)\nreturn v + core(x % 128 + 7000)",
                    (7100,), ((5050, 5085),)),
    "boundary": Case(f"let v = core({MAX-127} + x % 128)\nreturn v + core(x % 128)",
                     (MAX,), ((MAX-100, MAX-80),)),
    "duplicate": Case("let v = core(x)\nreturn v + core(x)", (767,), ((700, 741),)),
    "single": Case("let v = core(x)\nreturn v + v", (767,), ((700, 741),)),
    "cancel": Case("let v = core(x)\nreturn v - core(x)", (717,), ((700, 715),)),
    "hub": Case("let v = core(x % 128)\nreturn v / 16 + core(x)", (88,), ((50, 80),)),
}


def sources(name):
    c = CASES[name]

    def source(rev):
        lines = [f"if x >= {lo} && x < {hi} {{ return {'6 + 1' if rev else '7'} }}"
                 for lo, hi in c.noise]
        lines.extend(f"if x == {k} {{ return {7+rev} }}" for k in c.keys)
        lines.append("return x % 32 + 1")
        return render(dict(core="\n".join(lines), output=c.body))

    return source(0), source(1), "output", "core"


def reference(name, x, rev):
    c = CASES[name]

    def f(a):
        if any(lo <= a < hi for lo, hi in c.noise):
            return 7
        return 7 + rev if a in c.keys else (a & 31) + 1

    v = f(x)
    if name in ("early", "late", "tail", "middle", "absent", "dense"):
        return v, v + f(x >> 1), (x, x >> 1)
    if name in ("pair", "triple", "masked"):
        return v, (v >> 4) + f(x >> 1), (x, x >> 1)
    if name == "shared":
        return v, 50*f(x >> 4) + v, (x >> 4, x)
    if name == "outside":
        a = 5000 + (x & 127)
        return v, f(a) + f(a+2000), (a, a+2000)
    if name == "boundary":
        b = x & 127
        a = 2**64 - 128 + b
        return v, f(a) + f(b), (a, b)
    if name in ("duplicate", "cancel", "single"):
        return v, 0 if name == "cancel" else v*2, (x,) if name == "single" else (x, x)
    if name == "hub":
        return v, (f(x & 127) >> 4) + v, (x & 127, x)
    raise ValueError(name)


def manifest():
    for name in CASES:
        left, right, *_ = sources(name)
        yield dict(name=name, before=sha256(left.encode()).hexdigest(), after=sha256(right.encode()).hexdigest())


if __name__ == "__main__":
    writer = csv.DictWriter(sys.stdout, ["name", "before", "after"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest())
