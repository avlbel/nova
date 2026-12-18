"""Fixed oracle, including line and column, independent of the expression walker."""
from impact.returns.effects import analyze, predict, Trap, MAX
from impact.returns.native import run, check
from trials.tasks import render


def verify():
    inner = Trap("zero divisor", "5:8")
    outer = Trap("zero divisor", "8:8")
    overflow = Trap("overflow", "5:8")
    body = "return x"
    # target before/after, two wrappers, x, target outcomes, consumer outcomes
    cases = {
        "shift": (body, body+"\n", "10 / core(x)", "relay(x) % x",
                  0, (0, 0), (inner, Trap("zero divisor", "6:8"))),
        "two": (body, "return 1", "10 / core(x)", "relay(x) % x",
                0, (0, 1), (inner, outer)),
        "same": (body, "return 1", "core(x)", "relay(x) % x",
                 0, (0, 1), (outer, outer)),
        "target": ("return 1 / x", body, "core(x) - 1", "relay(x) / x",
                   0, (Trap("zero divisor", "2:8"), 0), (Trap("zero divisor", "2:8"), overflow)),
        "add": (body, "return 0", "1 + core(x)", "relay(x)",
                MAX, (MAX, 0), (overflow, 1)),
        "multiply": (body, "return 1", "core(x) * 2", "relay(x)",
                     MAX, (MAX, 1), (overflow, 2)),
        "remainder": (body, "return 3", "7 % core(x)", "relay(x)",
                      0, (0, 3), (inner, 1)),
        "subtract": (body, "return 2", "2 - core(x)", "relay(x)",
                     3, (3, 2), (overflow, 0)),
    }
    records = {}
    for name, (old, new, relay, out, x, values, results) in cases.items():
        src = [render(dict(core=b, relay="return "+relay, output="return "+out)) for b in (old, new)]
        plan = analyze(*src, "output", "core")
        targets = [check(run(s, "core", [x], single=True)[x], v) for s, v in zip(src, values)]
        pair, steps = predict(plan, x, {x: values})
        assert pair == results, (name, pair, results)
        outputs = [check(run(s, "output", [x], single=True)[x], v) for s, v in zip(src, pair)]
        records[name] = dict(x=x, target=targets, output=outputs, steps=steps)
    return records
