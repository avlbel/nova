"""Structural acceptance, fallback and fresh specialization across multiple functions."""
import engine
from check import CASES, formula
from ir01 import optimize
from short_output import Early, Shared
from syntax01 import Error


def diagnose(source, backend=None):
    try:
        optimize(source, compact=True, library=True, _output=backend)
    except Error as e:
        return e.code, e.pos, e.message
    raise AssertionError("ill-typed program accepted")


def inspect(source, expected):
    for backend in (Early, Shared):
        output, _ = optimize(source, compact=True, library=True, _output=backend)
        c = output.build(True)
        applied = {k for k, v in output.decisions.items() if v["applied"]}
        assert applied == set(expected)
        assert set(output.bodies) == (applied if backend is Shared else set())
        assert c.count("if (n == 0) return 0;") == len(applied)
        for k in applied:
            body = output.done[k].split("size_t fn_"+k+"(")[-1]
            assert body.index("if (n == 0) return 0;") < body.index("size_t m =")
            assert body.index("(void)fn_") < body.index("(void)index_of")
            if backend is Shared:
                assert c.count("static void nova_map_"+k+"(") == 1
                assert body.count("nova_map_"+k+"(") == 1
        if not applied:
            assert c == engine.emit(source, "base")


def test():
    for task in engine.TASKS:
        inspect(engine.text(task), [] if task == "branch" else ["work"])
    a = engine.text("level")
    b = engine.text("hours").replace("charge", "f").replace("work", "map2").replace("run", "more")
    inspect(b, ["map2"])
    inspect(a + b, ["work", "map2"])
    shared = a + "fn extra(x:usize)->usize { return charge(x) }\n"
    inspect(shared, [])
    inspect(shared+b, ["map2"])
    for changed in (
        a.replace("i + 1", "i + 2"), a.replace("a[i]", "a[0]"),
        a.replace("i < a.len", "i < out.len"), a.replace("return i\n", "return 0\n"),
        a.replace("out[i]", "out[i+1]"), a.replace("i < a.len", "i <= a.len")
    ):
        inspect(changed, [])
    for name, expr in CASES.items():
        inspect(formula(expr)+engine.RUN, [] if name in ("large", "divisor") else ["work"])
    for source, code in ((a.replace("work(&src", "other(&src"), "E_UNKNOWN"),
                         (a.replace("work(&src, &mut dst)", "work(&src, &dst)"), "E_TYPE")):
        result = diagnose(source)
        assert result[0] == code and diagnose(source, Early) == result == diagnose(source, Shared)
    print("ok: 21 programs in both modes and two diagnostic controls")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    test()
