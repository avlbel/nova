"""Diagnostic controls outside the nontrapping scoring corpus."""
from impact.delta.conditions import compare
from impact.returns.effects import analyze, predict, Trap, MAX
from impact.returns.native import run, check
from trials.tasks import render


def verify():
    zero = Trap("zero divisor", "2:8")
    overflow = Trap("overflow", "2:8")
    division = "return 10 / adjust(x)"
    # Target sources, consumer, input, independent target and consumer outcomes, membership.
    cases = {
        "moved_target": ("return 9 / x", "\nreturn 9 / x", "return adjust(x) % x", 0,
                         (zero, Trap("zero divisor", "3:8")), (zero, Trap("zero divisor", "3:8")), True),
        "moved_caller": ("return x", "\nreturn x", division, 0,
                         (0, 0), (Trap("zero divisor", "5:8"), Trap("zero divisor", "6:8")), False),
        "inner_first": ("return x - 1", "return x", division, 0,
                        (overflow, 0), (overflow, Trap("zero divisor", "5:8")), True),
        "order": ("return (9 / x) + (x - 1)", "return (x - 1) + (9 / x)", division, 0,
                  (Trap("zero divisor", "2:9"), Trap("overflow", "2:9")),
                  (Trap("zero divisor", "2:9"), Trap("overflow", "2:9")), True),
        "maximum": ("return x", "return x + 1", "return adjust(x)", MAX,
                    (MAX, overflow), (MAX, overflow), True),
        "short": ("return 7", "if x == 0 || 9 / x > 0 { return 7 }\nreturn 2",
                  "return adjust(x)", 0, (7, 7), (7, 7), None),
    }
    records = {}
    for name, (old, new, output, x, values, results, candidate) in cases.items():
        src = [render(dict(adjust=b, view=output)) for b in (old, new)]
        delta = compare(*src, "adjust")
        if candidate is None:
            assert delta.reason
        else:
            assert delta.matches(x) == candidate
        plan = analyze(*src, "view", "adjust")
        targets = [check(run(s, "adjust", [x], single=True)[x], v) for s, v in zip(src, values)]
        pair, steps = predict(plan, x, {x: values})
        assert pair == results, (name, pair)
        outputs = [check(run(s, "view", [x], single=True)[x], v) for s, v in zip(src, pair)]
        records[name] = dict(x=x, candidate=candidate, delta=delta.summary(),
                             target=targets, output=outputs, steps=steps)
    return records
