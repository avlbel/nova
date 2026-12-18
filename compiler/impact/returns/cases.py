"""Public pairs and separate formulas for checking ordinary successful runs."""
from impact.arguments import cases
from impact.arguments.diversity import control
from trials.tasks import render

PRIOR = [*cases.CASES, "factor"]
EXTRA = ["twins0", "twins3", "nested", "double"]


def sources(name):
    if name in cases.CASES:
        return cases.sources(name)
    if name == "factor":
        return control()
    if name.startswith("twins"):
        def make(n):
            return render(dict(core=f"if x % 8 == {name[-1]} {{ return {1+n} }}\n"
                                    f"if x % 8 < 4 {{ return {n} }}\nreturn 0",
                               output="return core(x) / 2"))
        return make(0), make(1), "output", "core"

    def make(body):
        if name == "nested":
            return render(dict(core=body, relay="return 11 - core(x % 8)",
                               output="return 24 / relay(x)"))
        assert name == "double"
        return render(dict(core=body, output="return core(x) + core(x / 2)"))
    return make("return x % 8"), make("if x % 8 == 4 { return 5 }\nreturn x % 8"), "output", "core"


def reference(name, x, new):
    if name in cases.CASES:
        return cases.reference(name, x, new)
    if name == "factor":
        def value(y):
            return (y & 31) + new * ((y & 31) < 4)
        return value(x), value(x >> 2) * (x & 3), x >> 2
    low = x & 7
    if name.startswith("twins"):
        match = int(low == int(name[-1]))
        return match + new * (low < 4), new * match, x
    v = low + new * (low == 4)
    if name == "nested":
        return v, [2, 2, 2, 3, 3, 4, 4, 6][low] + new * (low == 4), low
    other = (x >> 1) & 7
    return v, v + other + new * (other == 4), None  # Two calls, no single argument.
