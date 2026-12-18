"""Measure bounded arguments and single-use local results. Read published tables by default."""
import argparse
from functools import partial
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import packed, read
from impact.delta import cases as previous
from impact.delta.conditions import compare
from impact.delta.study import hinted
from impact.guards.study import DOMAIN, INPUTS, execute
from impact.paths import cases
from impact.paths.traps import verify as traps
from impact.returns.effects import analyze, choose, predict
from impact.returns.native import compiled, run
from impact.transfer import cases as transfer
from impact.transfer.study import CAP, request, verify_file

MODES = {"combined": {}, "offset": dict(offsets=True), "local": dict(bindings=True),
         "both": dict(offsets=True, bindings=True)}
FULL = {"full": "combined", "extended": "both"}


def select_batches(a, b, entry, target):
    """No case names, templates, consumer driver or reference formula."""
    plans = {m: analyze(a, b, entry, target, **opts) for m, opts in MODES.items()}
    delta = compare(a, b, target)
    limited, complete = {}, {}
    with compiled(a, target) as old, compiled(b, target) as new:
        for mode, effects in plans.items():
            limited[mode] = hinted(effects, delta, old, new, True)
        # Both full orders are fixed after all capped requests. Charge each for its own table.
        for mode, key in FULL.items():
            effects = plans[key]
            plan = effects.before
            extra = set()
            if not plan.reason:
                for x in DOMAIN:
                    arg = plan.argument_at(x)
                    if arg is not None and arg not in DOMAIN:
                        extra.add(arg)
            values = request(old, new, [*DOMAIN, *sorted(extra)])
            xs, stats = choose(effects, values)
            complete[mode] = xs, stats, values
    return plans, limited, complete


def instrument(name, source, reference, effects):
    """Count in a diagnostic copy, separately from ordinary consumer runs."""
    a, b, entry, target = source
    records = []
    for rev, src in enumerate((a, b)):
        data = execute(src, entry, target, True, capture=True)
        for x in INPUTS:
            v, out, actual = reference(x, rev)
            # The double-call control records the last argument in evaluation order.
            expected = (2, x >> 1) if name == "double" else (1, actual)
            assert data[x] == (v, out, *expected), (name, x, rev, data[x])
            if not effects.before.reason:
                assert expected == (1, effects.before.argument_at(x))
        records.append(dict(version=rev, inputs=len(data), calls=sum(row[2] for row in data.values()),
                            first=data[0][3], last=data[2**64-1][3]))
    return records


def measure(group, name, source, reference, enc, diagnostic):
    plans, limited, complete = select_batches(*source)
    a, b, entry, target = source
    # Only now start consumers, inspect their call counts and use the case oracle.
    left, right = (run(src, entry, DOMAIN) for src in (a, b))
    changed = {x for x in DOMAIN if left[x] != right[x]}
    truth = {}
    for x in DOMAIN:
        v, w = (reference(x, rev) for rev in (0, 1))
        assert (v[1], w[1]) == (left[x], right[x]) and v[2] == w[2], (name, x)
        truth[x] = v[2]
    for _, _, values in complete.values():
        for arg, pair in values.items():
            assert pair == tuple(reference(arg, rev)[0] for rev in (0, 1)), (name, arg)

    evidence = {}
    if diagnostic:
        evidence["counts"] = instrument(name, source, reference, plans["both"])
        evidence["plans"] = {m: p.summary() for m, p in plans.items()}

    rows = []
    for mode in (*MODES, *FULL):
        effects = plans[FULL.get(mode, mode)]
        plan = effects.before
        known = not plan.reason
        actual = {}
        if known:
            for x, arg in truth.items():
                assert plan.argument_at(x) == arg, (name, mode, x)
                if arg is not None:
                    actual[x] = arg
            assert changed <= actual.keys()
        if mode in FULL:
            xs, stats, values = complete[mode]
            args = list(values)
            assert set(args) == set(DOMAIN).union(actual.values())
            coverage = "complete" if known else "unknown"
            visible, evaluated, steps = stats["visible"], stats["calls"], stats["steps"]
            if known:
                assert visible == len(changed) and evaluated == len(actual)
                for x in actual:
                    assert predict(effects, x, values)[0] == (left[x], right[x])
        else:
            s, data, stats = limited[mode]
            xs, args, coverage = s.xs, s.queries, s.coverage
            assert len(args) == (min(CAP, len(set(actual.values()))) if known else CAP)
            assert len(set(args)) == len(args) and set(args) == data.keys()
            for arg in args:
                assert data[arg] == tuple(reference(arg, rev)[0] for rev in (0, 1))
            checked = {x for x, arg in actual.items() if arg in data}
            assert s.predictions == {x: (left[x], right[x]) for x in checked}
            assert set(s.visible) == changed & checked
            visible, evaluated, steps = len(s.visible), len(checked), s.steps
        assert len(set(xs)) == 3 and all(x in DOMAIN for x in xs)
        assert not visible or xs[0] in changed
        outside = [a for a in args if a not in DOMAIN]
        payload = json.dumps(effects.summary(), separators=(",", ":"))
        rows.append(dict(group=group, name=name, method=mode, observed=len(changed), coverage=coverage,
                         queries=len(args), outside=len(outside),
                         arguments=packed(args) if mode in MODES else ("0..2047 " + packed(outside)).strip(),
                         checks=stats.get("checks", 0), guards=stats.get("guards", 0),
                         evaluated=evaluated, steps=steps, tokens=len(enc.encode(payload)),
                         visible=visible, forecast=int(bool(visible)), xs=packed(xs),
                         found1=int(xs[0] in changed), found3=int(not changed.isdisjoint(xs))))
    return rows, evidence


def series():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    for folder, mod in (("transfer", transfer), ("delta", previous), ("paths", cases)):
        verify_file(HERE.parent/folder, "manifest.csv", list(mod.manifest()))
    prior = {(r["name"], r["method"]): r for r in read(HERE.parent/"delta"/"matrix.csv")}
    for case in transfer.corpus():
        yield measure("transfer", "/".join(map(str, case)), transfer.sources(*case),
                      partial(transfer.reference, *case), enc, case[0] in ("shift", "local")), prior
    for group, mod in (("delta", previous), ("new", cases)):
        for name in mod.CASES:
            yield measure(group, name, mod.sources(name), partial(mod.reference, name),
                          enc, group == "new"), prior


def report(rows):
    for group in ("transfer", "delta", "new"):
        part = [r for r in rows if r["group"] == group]
        print(group, "regressions", sum(int(r["observed"]) > 0 for r in part if r["method"] == "both"))
        hits = {}
        for mode in (*MODES, *FULL):
            sel = [r for r in part if r["method"] == mode]
            hits[mode] = {r["name"] for r in sel if int(r["forecast"])}
            print(mode, "unknown", sum(r["coverage"] == "unknown" for r in sel),
                  {k: sum(int(r[k]) for r in sel) for k in (
                      "forecast", "found1", "found3", "queries", "outside", "guards", "checks",
                      "evaluated", "steps", "tokens")})
        print("vs combined: gains", len(hits["both"] - hits["combined"]),
              "losses", len(hits["combined"] - hits["both"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--out", type=Path)
    args.add_argument("--verify", action="store_true")
    args.add_argument("--example")
    opts = parser.parse_args()
    root = opts.out or HERE
    if opts.example:
        data = json.loads((root/"evidence.json").read_text())
        if opts.example not in data:
            parser.error("available: " + ", ".join(data))
        print(json.dumps(data[opts.example], indent=2))
        sys.exit(0)
    if opts.out or opts.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        rows, evidence = [], {}
        for (batch, ex), prior in series():
            for r in batch:
                if r["group"] != "new" and r["method"] in ("combined", "full"):
                    saved = prior[r["name"], r["method"]]
                    assert all(str(r[k]) == saved[k] for k in saved.keys() & r.keys()), r["name"]
                if r["group"] == "new" and r["method"] == "both":
                    assert (r["coverage"] == "unknown") == (r["name"] in cases.NEGATIVE)
            if ex:
                evidence[batch[0]["name"]] = ex
            rows.extend(batch)
        stops = traps()
        if opts.out:
            root.mkdir()
        verify_file(root, "matrix.csv", rows, bool(opts.out))
        for filename, obj in (("evidence.json", evidence), ("traps.json", stops)):
            if opts.out:
                with (root/filename).open("x") as f:
                    f.write(json.dumps(obj, indent=2)+"\n")
            assert json.loads((root/filename).read_text()) == obj
    report(read(root/"matrix.csv"))
