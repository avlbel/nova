"""Follow-up after seeing the misses. Prioritize before querying the target."""
import argparse
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import CASES, batches, packed, read
from impact.budget.sampling import LIMITS
from impact.guards.study import DOMAIN
from impact.returns.effects import analyze, injective_steps
from impact.returns.cases import sources
from impact.returns.native import compiled, run
from trials.tasks import render


def window():
    def source(body):
        return render(dict(core=body, output="if x % 4 == 0 { return core(x) }\nreturn core(x) % 4"))
    return source("return 1"), source("if x == 1 { return 2 }\nreturn 1"), "output", "core"


def preference(effects):
    preferred = set()
    checks = 0
    plan = effects.before
    if not plan.reason:
        for x in DOMAIN:
            call = plan.call_at(x)
            if call is not None:
                ok, count = injective_steps(plan.returns[call[0]], x)
                checks += count
                if ok:
                    preferred.add(call[1])
    return preferred, checks


def compare(name, published):
    a, b, entry, target = window() if name == "window" else sources(name)
    effects = analyze(a, b, entry, target)
    preferred, checks = preference(effects)
    with compiled(a, target) as old, compiled(b, target) as new:
        regular = batches(effects, old, new, methods=["scan"])
        priority = batches(effects, old, new, methods=["scan"], preferred=preferred)
        v, w = old(DOMAIN), new(DOMAIN)
    left, right = (run(src, entry, DOMAIN) for src in (a, b))
    changed = {x for x in DOMAIN if left[x] != right[x]}
    if name == "window":
        assert changed == {1}
        for x in DOMAIN:
            assert v[x] == left[x] == 1 and w[x] == right[x] == 1 + (x == 1)
    for cap in LIMITS:
        row = dict(name=name, limit=cap, preferred=len(preferred), checks=checks)
        for label, series in (("scan", regular), ("priority", priority)):
            s, data = series["scan", cap]
            assert data == {a: (v[a], w[a]) for a in s.queries}
            assert all(pair == (left[x], right[x]) for x, pair in s.predictions.items())
            if label == "scan" and name != "window":
                r = published[name, cap]
                assert (packed(s.queries), packed(s.xs), len(s.visible)) == (
                    r["queries"], r["xs"], int(r["visible"]))
            row[label+"_xs"] = packed(s.xs)
            row[label+"_forecast"] = int(bool(s.visible))
            for n in (1, 3):
                row[label+str(n)] = int(not changed.isdisjoint(s.xs[:n]))
        assert len(regular["scan", cap][0].queries) == len(s.queries)
        row.update(queries=packed(s.queries), evaluated=len(s.predictions), steps=s.steps)
        yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    published = {(r["name"], int(r["limit"])): r for r in read(HERE/"matrix.csv") if r["method"] == "scan"}
    records = [r for name in CASES+["window"] for r in compare(name, published)]
    if args.out:
        with args.out.open("x", newline="") as out:
            writer = csv.DictWriter(out, list(records[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
    assert read(args.out or HERE/"priority.csv") == [{k: str(v) for k, v in r.items()} for r in records]
    for cap in LIMITS:
        part = [r for r in records if r["limit"] == cap and r["name"] != "window"]
        print(cap, {k: sum(r[k] for r in part) for k in (
            "scan_forecast", "priority_forecast", "priority1", "priority3", "checks", "evaluated", "steps")})
        print("changed forecasts", [(r["name"], r["priority_forecast"]) for r in records
                                    if r["limit"] == cap and r["scan_forecast"] != r["priority_forecast"]])
