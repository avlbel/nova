"""Fixed process oracles for the accepted paths and justified refusals."""
from impact.returns.effects import analyze, predict, Trap, MAX
from impact.returns.native import run, check
from trials.tasks import render


def verify():
    pos = lambda site: Trap("zero divisor", site)
    overflow = lambda site: Trap("overflow", site)
    call = "let v = core(x)\n"
    high = f"let v = core((x % 8) + {MAX-7})\nreturn v + 1"
    # old and new targets, caller, x, paired target inputs to prediction (None on refusal), outputs
    cases = {
        "moved": ("return x", "\nreturn x", call+"return 9 / v",
                  0, (0, 0), (pos("6:8"), pos("7:8"))),
        "two": ("return x", "return 1", call+"let t = 10 / v\nreturn t % x",
                0, (0, 1), (pos("6:9"), pos("7:8"))),
        "target": ("return 9 / x", "return x", call+"return v - 1",
                   0, (pos("2:8"), 0), (pos("2:8"), overflow("6:8"))),
        "high": ("return x", "return x % 8", high,
                 MAX, (MAX, 7), (overflow("6:8"), 8)),
        "sum": ("return x", "return 1 / x", "let v = core(x + 1)\nreturn v - 1",
                MAX, None, (overflow("5:14"), overflow("5:14"))),
        "between": ("return 7 / x", "return x", call+"let w = 10 / x\nreturn v + w",
                    0, None, (pos("2:8"), pos("6:9"))),
        "range": ("return x", "return 0", "let v: int[0..7] = core(x)\nreturn 1 / v",
                  8, None, (Trap("range int[0..7]", "5:20"), pos("6:8"))),
    }
    out = {}
    for name, (old, new, body, x, values, results) in cases.items():
        src = [render(dict(core=b, output=body)) for b in (old, new)]
        plan = analyze(*src, "output", "core", offsets=True, bindings=True)
        record = dict(x=x, refusal=plan.before.reason)
        if values is None:
            assert plan.before.reason, name
        else:
            assert plan.before.argument_at(x) == x
            record["target"] = [check(run(s, "core", [x], single=True)[x], v)
                                for s, v in zip(src, values)]
            pair, steps = predict(plan, x, {x: values})
            assert pair == results, (name, pair)
            record["steps"] = steps
        record["output"] = [check(run(s, "output", [x], single=True)[x], v)
                            for s, v in zip(src, results)]
        out[name] = record
    return out
