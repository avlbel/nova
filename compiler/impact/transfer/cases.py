"""Generate the precommitted Nova pairs and independent expected observations."""
import csv
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.tasks import render

SEED = "e0a70a0bef7fff4360824cbe8aa9ec25ca9c0aa59f74b21f67806095a4cc5a4d"
BODIES = {
    "tariff": """let y = x / 8
if y % 4 == 2 { return 11 + core(y) }
return core(y) % 8""",
    "bucket": """let y = x % 256
if y >= 192 { return 3 * core(y) }
return core(y) / 8""",
    "prefix": """let y = x % 256
if y < 64 { return 500 - core(y) }
return core(y) % 8""",
    "stride": """let y = x / 8
if y % 4 == 1 { return 2 * core(y) }
return core(y) / 4""",
    "mixed": """let y = x % 256
if x < 256 && y >= 128 { return 100 + core(y) }
return core(y) % 8""",
    "blocked": """let y = x / 8
if y >= 128 { return 7 }
return core(y) % 8""",
    "shift": "return core((x % 255) + 1)",
    "local": "let v = core(x / 8)\nreturn v % 8",
}
FAMILIES = tuple(BODIES)


def corpus():
    if sha256((HERE/"PLAN.md").read_bytes()).hexdigest() != SEED:
        raise ValueError("the sampling plan changed")
    for f in FAMILIES:
        for start in range(0, 256, 64):
            order = sorted(range(start, start+64), key=lambda k: sha256(f"{SEED}/{f}/{k}".encode()).digest())
            for k in order[:2]:
                for d in (1, 8):
                    yield f, k, d


def sources(f, k, d):
    def make(body):
        return render(dict(core=body, output=BODIES[f]))
    old = "return x % 32"
    new = f"if x % 256 == {k} {{ return (x % 32) + {d} }}\n" + old
    return make(old), make(new), "output", "core"


def manifest():
    for f, k, d in corpus():
        a, b, _, _ = sources(f, k, d)
        yield dict(family=f, k=k, delta=d, before=sha256(a.encode()).hexdigest(),
                   after=sha256(b.encode()).hexdigest())


def reference(f, k, d, x, new):
    """Stand-alone target, output, actual target argument or bypass."""
    def value(arg):
        return (arg & 31) + d * new * ((arg & 255) == k)
    if f == "blocked" and x >= 1024:
        return value(x), 7, None
    if f == "shift":
        arg = x % 255 + 1
    elif f in ("bucket", "prefix", "mixed"):
        arg = x & 255
    else:
        arg = x >> 3
    v = value(arg)
    if f == "tariff":
        result = v + 11 if (x >> 3) & 3 == 2 else v & 7
    elif f == "bucket":
        result = v * 3 if (x & 192) == 192 else v >> 3
    elif f == "prefix":
        result = 500 - v if (x & 192) == 0 else v & 7
    elif f == "stride":
        result = v << 1 if x & 24 == 8 else v >> 2
    elif f == "mixed":
        result = 100 + v if 128 <= x < 256 else v & 7
    elif f in ("blocked", "local"):
        result = v & 7
    elif f == "shift":
        result = v
    else:
        raise ValueError(f)
    return value(x), result, arg


if __name__ == "__main__":
    writer = csv.DictWriter(sys.stdout, ["family", "k", "delta", "before", "after"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest())
