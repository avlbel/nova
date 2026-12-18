"""Public sources and independent integer reference for the technical study."""
from trials.rare.play import TASKS, bodies
from trials.rare.oracle import expected
from trials.tasks import render

EXTRA = {
    "late": ("return core(x)", "if x % 256 < 192 { return 1 }\nreturn relay(x)"),
    "split": ("if x % 256 == 199 { return core(x) }\nreturn 1",
              "if x % 64 == 39 { return core(x) }\nreturn relay(x)"),
    "conflict": ("if x % 2 == 0 { return core(x) }\nreturn 1",
                 "if x % 2 == 1 { return relay(x) }\nreturn 1"),
    "loss": ("return core(x)",
             "if x % 256 < 128 { return relay(x) % 2 }\nreturn relay(x)"),
}


def sources(name):
    if name in TASKS:
        return render(bodies(name, False)), render(bodies(name)), "legacy", "unit"
    relay, output = EXTRA[name]
    def make(body):
        return render(dict(core=body, relay=relay, output=output))
    return make("return x % 32"), make("if x % 32 == 7 { return 9 }\nreturn x % 32"), "output", "core"


def reference(name, x, new):
    """Value in the target, return of the consumer, number of entries in the target."""
    if name in EXTRA:
        v = x & 31
        if new and v == 7:
            v = 9
        if name == "loss":
            return v, v & 1 if x & 128 == 0 else v, 1
        reached = {"late": x & 192 == 192,
                   "split": x & 63 == 39 or x & 255 == 199,
                   "conflict": False}[name]
        return v, v if reached else 1, int(reached)
    k = x & 1023
    previous = expected(name, x)[1]
    if name == "jet":
        level = (k >> 7) + int(new and k == 731)
        return level, previous + int(new and k == 731), 1
    if name == "dune":
        return (x & 255) or (256 if new else 0), previous, 1
    if name == "reef":
        return int((k & 511) >= 319 - int(new)), previous + int(new and k == 830), k >> 9
    if name == "mesa":
        v = x & 2047
        return v + int(new and v == 1613), previous, 0
    if name == "pine":
        return int(k >= 600 + int(new)), previous, int(k >= 700)
    if name == "ford":
        return (x & 63) or (64 if new else 0), previous + 64 * int(new and k == 0), int(k == 0)
    raise KeyError(name)
