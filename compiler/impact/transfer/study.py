"""Check the frozen #75 query orders on the new families. Default: read saved tables."""
import argparse
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.priority import preference
from impact.budget.sampling import select
from impact.budget.study import packed, read
from impact.guards.study import DOMAIN
from impact.returns.effects import analyze, choose, predict
from impact.returns.native import compiled, run
from impact.transfer.cases import FAMILIES, corpus, manifest, reference, sources
from impact.transfer.census import forecast, summarize, visible_count

CAP = 64
METHODS = ("scan", "priority", "full")


def request(old, new, args):
    a, b = old(args), new(args)
    return {x: (a[x], b[x]) for x in args}


def limited(effects, old, new, method):
    supplied = {}

    def fetch(args):
        assert not supplied and len(set(args)) == len(args) <= CAP
        supplied.update(request(old, new, args))
        return supplied

    preferred, checks = preference(effects) if method == "priority" else (None, 0)
    selection = select(effects, "scan", CAP, fetch, preferred=preferred)
    assert list(supplied) == selection.queries
    return selection, supplied, checks


def measure(case):
    f, k, d = case
    a, b, entry, target = sources(*case)
    effects = analyze(a, b, entry, target)
    known = not effects.before.reason
    assert known == (f not in ("shift", "local")), (f, effects.before.reason)
    with compiled(a, target) as old, compiled(b, target) as new:
        choices = {m: limited(effects, old, new, m) for m in METHODS[:-1]}
        # Freeze the restricted orders before requesting the full table.
        full = request(old, new, DOMAIN)
    baseline, counts = choose(effects, full)
    # No consumer driver or reference formula is used until all three orders are fixed.
    left, right = (run(src, entry, DOMAIN) for src in (a, b))
    changed, arguments = set(), {}
    for x in DOMAIN:
        v, w = full[x]
        before, after = (reference(f, k, d, x, rev) for rev in (0, 1))
        assert before[:2] == (v, left[x]) and after[:2] == (w, right[x]), (case, x)
        if left[x] != right[x]:
            changed.add(x)
        if known:
            arg = effects.before.argument_at(x)
            assert arg == before[2] == after[2]
            if arg is not None:
                arguments[x] = arg
    assert len(changed) == visible_count(f, k, d)
    if known:
        assert counts["visible"] == len(changed) and counts["calls"] == len(arguments)
        assert changed <= arguments.keys()
        for x in arguments:
            assert predict(effects, x, full)[0] == (left[x], right[x])

    records = []
    for m in METHODS:
        if m == "full":
            xs, args, checks = baseline, DOMAIN, 0
            coverage = "complete" if known else "unknown"
            visible, evaluated, steps = counts["visible"], counts["calls"], counts["steps"]
        else:
            s, data, checks = choices[m]
            xs, args, coverage = s.xs, s.queries, s.coverage
            assert len(args) == CAP and data == {arg: full[arg] for arg in args}
            checked = {x for x, arg in arguments.items() if arg in data}
            assert s.predictions == {x: (left[x], right[x]) for x in checked}
            assert set(s.visible) == changed & checked
            visible, evaluated, steps = len(s.visible), len(checked), s.steps
        assert len(set(xs)) == 3 and all(x in DOMAIN for x in xs)
        assert bool(visible) == forecast(f, k, d, args), (case, m)
        assert not visible or xs[0] in changed
        records.append(dict(family=f, k=k, delta=d, quarter=k//64, method=m,
                            observed=len(changed), coverage=coverage, queries=len(args),
                            arguments=packed(args) if m != "full" else "0..2047",
                            checks=checks, evaluated=evaluated, steps=steps, visible=visible,
                            forecast=int(bool(visible)), xs=packed(xs),
                            found1=int(xs[0] in changed), found3=int(not changed.isdisjoint(xs))))
    return records


def verify_file(root, name, rows, write=False):
    path = root/name
    if write:
        with path.open("x", newline="") as out:
            writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    assert read(path) == [{k: str(v) for k, v in r.items()} for r in rows], name


def check_model():
    """Compare closed-form counts with the independent Python consumer at every x."""
    for f in FAMILIES:
        for d in (1, 8):
            for k in range(256):
                observed = sum(reference(f, k, d, x, 0)[1] != reference(f, k, d, x, 1)[1]
                               for x in DOMAIN)
                assert visible_count(f, k, d) == observed, (f, k, d)
    print("verified all 4096 model counts")


def report(rows, census):
    def total(part, key):
        return sum(int(r[key]) for r in part)

    groups = {m: [r for r in rows if r["method"] == m] for m in METHODS}
    print("C pairs", len(groups["scan"]), "changed", sum(int(r["observed"]) > 0 for r in groups["scan"]))
    for m, part in groups.items():
        print(m, {key: total(part, key) for key in
                  ("forecast", "found1", "found3", "queries", "checks", "evaluated", "steps")})
    for key in ("forecast", "found1", "found3"):
        hits = [{(r["family"], r["k"], r["delta"]) for r in groups[m] if int(r[key])}
                for m in METHODS]
        print(key, "gains", len(hits[1]-hits[0]), "losses", len(hits[0]-hits[1]))
    for key in ("family", "delta", "quarter"):
        for value in dict.fromkeys(r[key] for r in rows):
            part = [r for r in rows if r[key] == value]
            changed = sum(int(r["observed"]) > 0 for r in part if r["method"] == "full")
            print("C", key, value, "changed", changed, "forecasts",
                  {m: sum(int(r["forecast"]) for r in part if r["method"] == m) for m in METHODS})
    for f in (*FAMILIES, "all"):
        part = [r for r in census if f == "all" or r["family"] == f]
        print("model", f, {k: total(part, k) for k in
                           ("pairs", "changed", "scan", "priority", "full", "gains", "losses")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--out", type=Path)
    args.add_argument("--verify", action="store_true")
    args.add_argument("--check-model", action="store_true")
    opts = parser.parse_args()
    if opts.check_model:
        if not __debug__:
            parser.error("verification needs Python assertions")
        check_model()
        sys.exit(0)
    root = opts.out or HERE
    if opts.out or opts.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        verify_file(HERE, "manifest.csv", list(manifest()))
        rows = [r for case in corpus() for r in measure(case)]
        census = list(summarize(rows))
        if opts.out:
            root.mkdir()
        verify_file(root, "matrix.csv", rows, bool(opts.out))
        verify_file(root, "census.csv", census, bool(opts.out))
    report(read(root/"matrix.csv"), read(root/"census.csv"))
