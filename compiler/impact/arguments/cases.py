"""Public inputs, with independent Python models for the three observed facts."""
from trials.guards.play import TASKS, bodies
from trials.guards.oracle import expected
from trials.tasks import render

# relay, output. The first three cases use the same local edit.
EXTRA = {
    "cascade": ("if x % 2 == 1 { return 13 }\nreturn core((x / 2) % 32)",
                "return relay(x / 3)"),
    "fork": ("return core(x % 32)",
             "if x < 128 { return relay(x / 4) % 4 }\nreturn relay(x / 8)"),
    "alias": ("let part = x % 150\nreturn core(part / 5)", "return relay(x)"),
    "cover": ("return core(x % 64)", "return relay(x) % 4"),
    "opaque": ("return core((x % 32) + 1)", "return relay(x)"),
    "crowd": ("return core(x / 32)", "return relay(x) / 2"),
}
CASES = [*TASKS, *EXTRA]


def sources(name):
    if name in TASKS:
        return render(bodies(name, False)), render(bodies(name)), "legacy", "unit"
    relay, output = EXTRA[name]
    def make(body):
        return render(dict(core=body, relay=relay, output=output))
    new = ("if x % 32 <= 1 { return (x % 32) + 1 }\nreturn x % 32" if name == "crowd"
           else "if x % 32 == 5 { return 9 }\nreturn x % 32")
    return make("return x % 32"), make(new), "output", "core"


def reference(name, x, new):
    """Return stand-alone target result, consumer result and actual argument (None if absent)."""
    if name in TASKS:
        live, prior = expected(name, x)
        old = {"arch": x % 80, "bay": x % 48, "coil": x % 40, "drum": x % 90,
               "elm": int(x % 120 >= 83), "flint": int(x % 96 >= 54),
               "glow": x % 52, "hull": x % 72}[name]
        arg = {"arch": x if 400 <= x % 560 < 480 else None, "bay": x, "coil": x,
               "drum": x % 60, "elm": x if x % 120 <= 60 else None,
               "flint": x if x % 1440 // 96 == 4 else None,
               "glow": None, "hull": x % 216 // 3}[name]
        delta = {"arch": int(x % 560 == 423), "coil": 4 * (x % 360 == 251),
                 "flint": int(x % 1440 == 437), "hull": 5 * (51 <= x % 216 <= 53)}
        return live if new else old, prior + new * delta.get(name, 0), arg
    arg = {"cascade": (x // 6) & 31 if x % 6 < 3 else None,
           "fork": (x >> (2 if x < 128 else 3)) & 31,
           "alias": x % 150 // 5, "cover": x & 63,
           "opaque": 1 + (x & 31), "crowd": x >> 5}[name]

    def value(v):
        n = v & 31
        if name == "crowd":
            return n + int(new and n in (0, 1))
        return 9 if new and n == 5 else n

    result = 13 if arg is None else value(arg)
    if name == "cover" or (name == "fork" and x < 128):
        result &= 3
    if name == "crowd":
        result >>= 1
    return value(x), result, arg
