"""Bound paired target executions. Default to reading the published CSV files."""
import argparse
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.sampling import LIMITS, METHODS, ordering, probability, select
from impact.guards.study import DOMAIN
from impact.returns.cases import PRIOR, EXTRA, reference, sources
from impact.returns.effects import analyze, choose
from impact.returns.native import compiled, run

CASES = PRIOR + EXTRA


def packed(xs):
    return " ".join(map(str, xs))


def batches(effects, old, new, *, methods=METHODS, preferred=None):
    """Only these fresh target processes may supply input to the capped selectors."""
    choices = {}
    for method in methods:
        prior = []
        for limit in LIMITS:
            log = []
            values = {}

            def fetch(args):
                assert not log and len(set(args)) == len(args) <= limit
                log.extend(args)
                v, w = old(args), new(args)
                values.update({a: (v[a], w[a]) for a in args})
                return values

            s = select(effects, method, limit, fetch, preferred=preferred)
            assert s.queries == log and log[:len(prior)] == prior
            assert len(set(s.xs)) == 3 and all(x in DOMAIN for x in s.xs)
            choices[method, limit] = s, values
            prior = log
    return choices


def measure(name):
    a, b, entry, target = sources(name)
    effects = analyze(a, b, entry, target)
    with compiled(a, target) as old, compiled(b, target) as new:
        choices = batches(effects, old, new)
        # All twelve orders are frozen. Only now compute the full comparison.
        v, w = old(DOMAIN), new(DOMAIN)
    full = {x: (v[x], w[x]) for x in DOMAIN}
    base, counts = choose(effects, full)
    prior = read(HERE.parent/"returns"/"matrix.csv")
    published = next(r for r in prior if r["name"] == name)
    assert packed(base) == published["pair_xs"]
    before, after = (run(src, entry, DOMAIN) for src in (a, b))
    observed, arguments, hits = set(), {}, set()
    known = not effects.before.reason
    for x in DOMAIN:
        left, right = (reference(name, x, rev) for rev in (0, 1))
        assert left[:2] == (v[x], before[x]) and right[:2] == (w[x], after[x]), (name, x)
        if known:
            arg = effects.before.argument_at(x)
            assert arg == left[2] == right[2]
            if arg is not None:
                arguments[x] = arg
        if before[x] != after[x]:
            observed.add(x)
            if known:
                hits.add(arguments[x])
    assert len(observed) == int(published["observed"])
    assert not known or counts["visible"] == len(observed)
    total = len(set(arguments.values()))
    for (method, limit), (s, supplied) in choices.items():
        assert supplied == {a: full[a] for a in s.queries}
        if known:
            assert s.reachable == total and len(s.queries) == min(limit, total)
            checked = {x for x, arg in arguments.items() if arg in supplied}
            assert s.predictions == {x: (before[x], after[x]) for x in checked}
            assert set(s.visible) == observed & checked
            assert bool(s.visible) == bool(hits.intersection(s.queries))
            if s.coverage == "complete":
                assert set(s.visible) == observed
        else:
            assert s.coverage == "unknown" and not s.predictions and len(s.queries) == limit
        row = dict(name=name, method=method, limit=limit, observed=len(observed),
                   coverage=s.coverage, reachable=total if known else "",
                   exposing=len(hits) if known else "", calls=len(s.queries),
                   evaluated=len(s.predictions), steps=s.steps, visible=len(s.visible),
                   uniform=f"{probability(total, len(hits), limit):.12f}" if known else "",
                   queries=packed(s.queries), xs=packed(s.xs), full_xs=packed(base))
        for n in (1, 3):
            row[f"full{n}"] = int(not observed.isdisjoint(base[:n]))
            row[f"found{n}"] = int(not observed.isdisjoint(s.xs[:n]))
            assert row[f"full{n}"] == int(published[f"pair{n}"])
            assert not s.visible or row[f"found{n}"]
        yield row


def controls():
    # Identity consumer. Each residue represents one possible changed class.
    for method in METHODS:
        order = ordering(DOMAIN, method)
        assert sorted(order) == list(DOMAIN)
        for limit in LIMITS:
            for modulus in (32, 63, 64, 127, 2048):
                exposed = {a % modulus for a in order[:limit]}
                yield dict(method=method, limit=limit, modulus=modulus, detected=len(exposed))


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def check(root, filename, records, create):
    path = root/filename
    if create:
        with path.open("x", newline="") as f:
            writer = csv.DictWriter(f, list(records[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
    assert read(path) == [{k: str(v) for k, v in r.items()} for r in records], filename


def report(rows, tests):
    base = [r for r in rows if r["method"] == METHODS[0] and int(r["limit"]) == LIMITS[0]]
    print("full at 1 / 3:", *(sum(int(r[f"full{n}"]) for r in base) for n in (1, 3)))
    for limit in LIMITS:
        for method in METHODS:
            part = [r for r in rows if r["method"] == method and int(r["limit"]) == limit]
            controls_hit = [int(r["detected"]) for r in tests
                            if r["method"] == method and int(r["limit"]) == limit]
            print(limit, method, "predicted", sum(int(r["visible"]) > 0 for r in part),
                  "uniform", round(sum(float(r["uniform"] or 0) for r in part), 3),
                  {k: sum(int(r[k]) for r in part) for k in ("found1", "found3", "calls", "evaluated", "steps")},
                  "controls", controls_hit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--out", type=Path)
    args.add_argument("--verify", action="store_true")
    args.add_argument("--example", choices=CASES)
    opts = parser.parse_args()
    root = opts.out or HERE
    if not __debug__ and (opts.example or opts.out or opts.verify):
        parser.error("verification needs Python assertions")
    if opts.example:
        for row in measure(opts.example):
            print(row)
    else:
        if opts.out or opts.verify:
            rows = [r for name in CASES for r in measure(name)]
            tests = list(controls())
            if opts.out:
                root.mkdir()
            check(root, "matrix.csv", rows, bool(opts.out))
            check(root, "controls.csv", tests, bool(opts.out))
        report(read(root/"matrix.csv"), read(root/"controls.csv"))
