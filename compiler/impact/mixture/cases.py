"""Source templates, frozen sample and numerical reference for the transfer trial."""
import csv
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.tasks import render

SEED = "da43b8a41f5a3e79f121aa178b60e44bc9fa1ea240d16b34b344d960f81bfac4"
BODIES = {
    "slab": ("x / 7", "x % 197", "a * 53 + b"),
    "skew": ("x % 389", "x / 11 + 73", "a / 8 + b * 2"),
    "quotient": ("x % 509 + 4100", "x % 241 + 4221", "(700 + a) / b"),
    "trunk": ("(x / 23) % 29", "x / 3", "a + b % 8"),
    "stagger": ("x % 271", "1 + x % 271", "(a * 3 + b) % 16"),
    "mirror": ("x / 4", "(x % 1024) / 2", "a * b + a"),
    "islands": ("103 + x % 157", "x % 181 + 3500", "(a + 9) / 13 + b / 5"),
    "tier": ("x / 31 + 90", "(x / 5) % 83 + 79", "(a % 3) * 100 + b"),
}
SHAPES = ("point", "interval", "period", "two")
NOISE = ("quiet", "short", "long", "all")
LEVELS = (1, 3, 8, 16)


def arguments(f, x):
    if f == "slab":
        return x//7, x%197
    if f == "skew":
        return x%389, 73+x//11
    if f == "quotient":
        return 4100+x%509, 4221+x%241
    if f == "trunk":
        return (x%667)//23, x//3
    if f == "stagger":
        return x%271, x%271+1
    if f == "mirror":
        return x >> 2, (x >> 1) & 511
    if f == "islands":
        return x%157+103, 3500+x%181
    if f == "tier":
        return 90+x//31, 79+(x%415)//5
    raise ValueError(f)


def output(f, a, b):
    if f == "slab":
        return b+53*a
    if f == "skew":
        return 2*b + (a >> 3)
    if f == "quotient":
        return (a+700)//b
    if f == "trunk":
        return a + (b & 7)
    if f == "stagger":
        return (b + 3*a) & 15
    if f == "mirror":
        return a*(b+1)
    if f == "islands":
        return b//5 + (a+9)//13
    if f == "tier":
        return b + (a%3)*100
    raise ValueError(f)


@dataclass(frozen=True)
class Case:
    number: int
    family: str
    shape: str
    repetition: int
    key: int
    other: int
    delta: int
    noise: str
    lo: int
    hi: int

    def sources(self):
        key = self.key
        cond = {"point": f"x == {key}", "interval": f"x >= {key} && x < {key+5}",
                "period": f"x % 113 == {key%113}", "two": f"x == {key} || x == {self.other}"}[self.shape]
        a, b, result = BODIES[self.family]
        body = f"let a = core({a})\nlet b = core({b})\nreturn {result}"

        def source(rev):
            extra = f" + {self.delta}" if rev else ""
            base = "1 + x % 31" if rev else "x % 31 + 1"
            target = f"if {cond} {{ return x % 31 + 1{extra} }}\n"
            if self.noise in ("short", "long"):
                target += f"if x >= {self.lo} && x < {self.hi} {{ return {base} }}\n"
            target += "return " + (base if self.noise == "all" else "x % 31 + 1")
            return render(dict(core=target, output=body))

        return source(0), source(1), "output", "core"

    def value(self, x, rev):
        if self.shape == "interval":
            hit = 0 <= x-self.key < 5
        elif self.shape == "period":
            hit = (x-self.key) % 113 == 0
        elif self.shape == "two":
            hit = x == self.key or x == self.other
        else:
            hit = x == self.key
        return 1 + x % 31 + self.delta*rev*hit

    def reference(self, x, rev):
        a, b = arguments(self.family, x)
        return self.value(x, rev), output(self.family, self.value(a, rev), self.value(b, rev)), (a, b)


def corpus():
    if sha256((HERE/"PLAN.md").read_bytes()).hexdigest() != SEED:
        raise ValueError("the sampling plan changed")
    number = 0
    for family in BODIES:
        for shape in SHAPES:
            for rep in range(8):
                seed = f"{SEED}/{family}/{shape}/{rep}"

                def draw(label, n):
                    return int(sha256(f"{seed}/{label}".encode()).hexdigest(), 16) % n

                index = rep % 2
                key = arguments(family, draw("x", 2048))[index]
                other = arguments(family, draw("y", 2048))[1-index]
                if key == other:
                    other = next(y for x in range(2048) for y in arguments(family, x) if y != key)
                for noise, length in zip(NOISE, (0, 23, 97, 0)):
                    lo = max(0, key-draw(noise, length)) if length else 0
                    yield Case(number, family, shape, rep, key, other, LEVELS[rep//2],
                               noise, lo, lo+length)
                    number += 1


def manifest():
    for case in corpus():
        a, b, *_ = case.sources()
        yield dict(**vars(case), before=sha256(a.encode()).hexdigest(), after=sha256(b.encode()).hexdigest())


if __name__ == "__main__":
    writer = csv.DictWriter(sys.stdout, list(next(manifest())), lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest())
