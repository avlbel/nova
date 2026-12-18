"""Public controls for bounded offsets, local results and unsupported uses."""
import csv
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.arguments.mapping import MAX
from trials.tasks import render

# Changed target argument, consumer body. All values fit even at the upper end of usize.
CASES = {
    "above": (3092, "return core((x % 97) + 3000)"),
    "edge": (MAX, f"return core({MAX-7} + (x % 8))"),
    "relay": (165, "return link(11 + x % 601)"),
    "chain": (211, "let first = core(x / 4)\nlet next = 500 - first\nreturn next * 2"),
    "right": (101, "let denominator: usize = core(x % 127)\nreturn 400 / denominator"),
    "mask": (122, "let result = core(x % 150)\nreturn result % 4"),
    "joint": (2177, "let a = (x % 151) + 2040\nlet v = core(a)\nlet w = v + 3\nreturn 100 - w"),
    "repeat": (317, "let v = core(x)\nreturn v + v"),
    "double": (463, "let v = core(x)\nreturn v + core(x / 2)"),
    "discard": (121, "let v = core(x)\nreturn x % 17"),
    "branch": (237, "let v = core(x)\nif v == 7 { return 11 }\nreturn 12"),
    "range": (397, "let v: int[0..40] = core(x)\nreturn v"),
}
NEGATIVE = {"repeat", "double", "discard", "branch", "range"}


def sources(name):
    key, out = CASES[name]

    def source(n):
        items = dict(core=f"if x == {key} {{ return {n} }}\nreturn x % 32 + 1")
        if name == "relay":
            items["link"] = "return core(x / 3 + 37)"
        return render({**items, "output": out})

    return source(7), source(11 if name == "mask" else 8), "output", "core"


def manifest():
    for name in CASES:
        a, b, _, _ = sources(name)
        yield dict(name=name, before=sha256(a.encode()).hexdigest(), after=sha256(b.encode()).hexdigest())


def reference(name, x, new):
    """Stand-alone target, output, one argument or None for multiple calls."""
    def value(arg):
        if arg == CASES[name][0]:
            return 7 + new * (4 if name == "mask" else 1)
        return (arg & 31) + 1

    arg = {"above": 3000 + x % 97, "edge": MAX - 7 + (x & 7),
           "relay": (x % 601 + 11) // 3 + 37, "chain": x >> 2,
           "right": x % 127, "mask": x % 150, "joint": 2040 + x % 151}.get(name, x)
    v = value(arg)
    result = {"chain": 1000 - 2*v, "right": 400 // v, "mask": v & 3,
              "joint": 97 - v, "repeat": 2*v, "double": v + value(x >> 1),
              "discard": x % 17, "branch": 12 - (v == 7)}.get(name, v)
    return value(x), result, None if name == "double" else arg


if __name__ == "__main__":
    writer = csv.DictWriter(sys.stdout, ["name", "before", "after"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest())
