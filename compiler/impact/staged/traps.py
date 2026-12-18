"""Target answers and diagnostic prefixes, including a deliberate budget miss."""
from impact.returns.effects import Trap
from impact.returns.native import compiled, check, run
from impact.reuse.plan import analyze, replay
from impact.reuse.trace import events, recorded
from impact.staged.order import METHODS, schedule
from trials.tasks import render


def verify():
    zero = lambda pos: Trap("zero divisor", pos)
    twice = "let v = core(x)\nreturn (v + core(x / 2)) / v"
    late = "if x == 317 { return 0 }\nreturn 1"
    tests = {
        "moved": (("return x", "\nreturn x"), twice, 0, 2,
                  (zero("6:8"), zero("7:8")), ((0, 0), (0, 0))),
        "between": (("return 0 / x", "return 1 / x"), "let v = core(x)\nreturn 9 / v + core(x / 2)",
                    1, 2, (zero("6:8"), zero("2:8")), ((1,), (1, 0))),
        "late": ((late, "\n"+late), twice, 317, 64,
                 (zero("7:8"), zero("8:8")), ((317, 158), (317, 158))),
    }
    results = {}
    for name, (targets, body, x, cap, outcomes, traces) in tests.items():
        src = [render(dict(core=t, output=body)) for t in targets]
        plan = analyze(*src, "output", "core")
        assert not plan.reason
        with compiled(src[0], "core") as old, compiled(src[1], "core") as new:
            def fetch(args):
                if name != "between":
                    left, right = old(args), new(args)
                    return {a: (left[a], right[a]) for a in args}
                pairs = {}
                for a in args:
                    # Only these two arguments occur on this control.
                    assert a in (0, 1)
                    pair = (0, 1) if a else (zero("2:8"), zero("2:8"))
                    for call, value in zip((old, new), pair):
                        check(call([a], single=True)[a], value)
                    pairs[a] = pair
                return pairs

            orders = {m: schedule(plan, m, cap, fetch) for m in METHODS}
        actual = []
        for s, expected, trace in zip(src, outcomes, traces):
            record = check(run(s, "output", [x], single=True)[x], expected)
            p = recorded(s, [x])
            assert (p.returncode, p.stdout, p.stderr) == (record[0], record[1], events(trace)+record[2])
            actual.append(dict(calls=trace, output=record))
        selections = {}
        for m, r in orders.items():
            s = r.selection
            if name == "late":
                assert not s.visible and x not in s.xs and x not in s.predictions
                assert all(pair == (1, 1) for pair in r.answers.values())
            else:
                assert s.visible == [x] and s.predictions[x] == outcomes
                for rev, program in enumerate((plan.before, plan.after)):
                    answers = {a: pair[rev] for a, pair in r.answers.items()}
                    assert replay(program, x, answers)[:2] == (outcomes[rev], traces[rev])
            selections[m] = dict(batches=r.batches, visible=s.visible, xs=s.xs, coverage=s.coverage)
        results[name] = dict(x=x, actual=actual, methods=selections)
    return results
