"""Staged vs single batches. By default, read the published tables only."""
import argparse
from functools import partial
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read, packed
from impact.guards.study import DOMAIN
from impact.paths import cases as paths
from impact.returns.native import compiled, run
from impact.reuse import cases as reuse, pressure
from impact.reuse.plan import analyze
from impact.reuse.study import legacy
from impact.reuse.trace import verify_trace
from impact.staged import cases, traps
from impact.staged.order import schedule, METHODS
from impact.transfer.study import request, verify_file

LIMITS = (1, 2, 8, 16, 32, 64)
GROUPS = ("paths", "reuse", "pressure", "new")


def pressure_ref(m, x, rev):
    def f(a):
        if a in (532, 1064):
            return 7 + rev
        return 7 if 500 <= a < 500+m else (a & 31)+1
    return f(x), (f(x) >> 4) + f(x >> 1), (x, x >> 1)


def corpus():
    for name in ("repeat", "double"):
        yield "paths", name, paths.sources(name), partial(legacy, name)
    for name in reuse.CASES:
        if name not in reuse.NEGATIVE:
            yield "reuse", name, reuse.sources(name), partial(reuse.reference, name)
    for m in range(33):
        yield "pressure", str(m), (*pressure.sources(m), "output", "core"), partial(pressure_ref, m)
    for name in cases.CASES:
        yield "new", name, cases.sources(name), partial(cases.reference, name)


def batches(a, b, entry, target, limits=LIMITS):
    """No client output, reference function, case names or generator parameters."""
    plan = analyze(a, b, entry, target)
    assert not plan.reason, plan.reason
    with compiled(a, target) as old, compiled(b, target) as new:
        fetch = partial(request, old, new)
        choices = {(cap, m): schedule(plan, m, cap, fetch) for cap in limits for m in METHODS}
    return plan, choices


def validate(name, src, reference, plan, orders):
    a, b, entry, target = src
    left, right = (run(s, entry, DOMAIN) for s in (a, b))
    truth, calls = {}, {}
    for x in DOMAIN:
        v, w = reference(x, 0), reference(x, 1)
        assert v[2] == w[2] and (v[1], w[1]) == (left[x], right[x]), (name, x)
        truth[x], calls[x] = (left[x], right[x]), v[2]
    changed = {x for x, (v, w) in truth.items() if v != w}
    reachable = {a for args in calls.values() for a in args}
    candidates = {a for a in reachable if plan.delta.matches(a)}
    rows = []
    for (cap, method), r in orders.items():
        s = r.selection
        assert s.reachable == len(reachable)
        assert 1 <= len(r.batches) <= (2 if method in ("split", "confirm") else 1)
        assert all(r.batches) and [a for batch in r.batches for a in batch] == s.queries
        assert len(set(s.queries)) == len(s.queries) == min(cap, len(reachable))
        assert set(s.queries) == set(r.answers) <= reachable
        for arg, pair in r.answers.items():
            assert pair == tuple(reference(arg, rev)[0] for rev in (0, 1)), (name, arg)
        complete = {x for x, args in calls.items() if all(a in r.answers for a in args)}
        assert s.predictions == {x: truth[x] for x in complete}
        assert set(s.visible) == changed & complete
        assert (s.coverage == "complete") == (len(complete) == len(DOMAIN))
        assert len(set(s.xs)) == 3 and all(x in DOMAIN for x in s.xs)
        assert not s.visible or s.xs[0] in changed
        first = r.batches[0]
        rows.append(dict(name=name, method=method, cap=cap, observed=len(changed),
                         candidates=len(candidates), queries=len(s.queries), batches=len(r.batches),
                         first=len(first), differences=sum(r.answers[a][0] != r.answers[a][1] for a in first),
                         outside=sum(a not in DOMAIN for a in s.queries), arguments=packed(s.queries),
                         coverage=s.coverage, evaluated=len(complete), steps=s.steps, visible=len(s.visible),
                         forecast=int(bool(s.visible)), xs=packed(s.xs), found1=int(s.xs[0] in changed),
                         found3=int(not changed.isdisjoint(s.xs))))
    return rows


def measure(name, source, reference):
    plan, orders = batches(*source)
    rows = validate(name, source, reference, plan, orders)
    traces = [verify_trace(s, partial(reference, rev=rev), p)
              for rev, (s, p) in enumerate(zip(source[:2], (plan.before, plan.after)))]
    return rows, traces


def previous():
    prior = {}
    for r in read(HERE.parent/"reuse"/"matrix.csv"):
        method = r["method"]
        if not method.startswith(("flat", "joint")):
            continue
        cap = int(method[-1]) if method[-1].isdigit() else 64
        group = "paths" if r["group"] == "paths" else "reuse"
        prior[group, r["name"], cap, method.rstrip("12")] = r
    for r in read(HERE.parent/"reuse"/"pressure.csv"):
        prior["pressure", r["m"], int(r["cap"]), r["method"]] = r
    return prior


def generate():
    for folder, mod in (("paths", paths), ("reuse", reuse), ("staged", cases)):
        verify_file(HERE.parent/folder, "manifest.csv", list(mod.manifest()))
    for name in reuse.NEGATIVE:
        assert analyze(*reuse.sources(name)).reason
    prior = previous()
    rows, evidence, comparisons = [], {}, 0
    for group, name, src, reference in corpus():
        results, traces = measure(name, src, reference)
        evidence[group+"/"+name] = traces
        for r in results:
            old = prior.get((group, name, r["cap"], r["method"]))
            if old:
                fields = (r.keys() & old.keys()) - {"method"}
                assert all(str(r[k]) == old[k] for k in fields), (name, r)
                comparisons += 1
            rows.append(dict(group=group, **r))
    assert comparisons == (2+11)*3*2 + 33*5*2
    return rows, evidence, traps.verify()


def report(rows):
    for group in GROUPS:
        part = [r for r in rows if r["group"] == group]
        print(group, "pairs", len({r["name"] for r in part}),
              "changes", len({r["name"] for r in part if int(r["observed"])}))
        print("cap", *METHODS, "(forecast/found1/found3/batches)")
        for cap in LIMITS:
            totals = []
            for method in METHODS:
                sel = [r for r in part if int(r["cap"]) == cap and r["method"] == method]
                totals.append("/".join(str(sum(int(r[k]) for r in sel))
                                       for k in ("forecast", "found1", "found3", "batches")))
            print(cap, *totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--out", type=Path)
    opts.add_argument("--verify", action="store_true")
    opts.add_argument("--example", help="group/name, e.g. new/middle")
    args = parser.parse_args()
    root = args.out or HERE
    if args.out or args.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        rows, evidence, stops = generate()
        if args.out:
            root.mkdir()
        verify_file(root, "matrix.csv", rows, bool(args.out))
        for filename, obj in (("traces.json", evidence), ("traps.json", stops)):
            payload = json.dumps(obj, indent=2)+"\n"
            if args.out:
                with (root/filename).open("x") as f:
                    f.write(payload)
            assert (root/filename).read_text() == payload
    rows = read(root/"matrix.csv")
    if args.example:
        sel = [r for r in rows if r["group"]+"/"+r["name"] == args.example and r["cap"] == "64"]
        if not sel:
            parser.error("unknown group/name")
        for r in sel:
            order = r["arguments"].split()
            n = int(r["first"])
            print(r["method"], "forecast", r["forecast"], "xs", r["xs"])
            print("  1", *order[:n])
            if order[n:]:
                print("  2", *order[n:])
    else:
        report(rows)
