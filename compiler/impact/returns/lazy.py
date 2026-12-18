"""Count distinct target queries needed to reproduce the frozen selection prefixes."""
import argparse
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.arguments.mapping import select_inputs
from impact.guards.study import DOMAIN
from impact.returns.cases import PRIOR, EXTRA, sources
from impact.returns.effects import analyze, predict
from impact.returns.native import run


def prefix(effects, lookup, budget):
    cache, visible = {}, []
    scanned = steps = 0

    def request(arg):
        if arg not in cache:
            cache[arg] = lookup(arg)
        return cache[arg]

    plan = effects.before
    if not plan.reason:
        for x in DOMAIN:
            scanned += 1
            arg = plan.argument_at(x)
            if arg is None:
                continue
            request(arg)
            pair, n = predict(effects, x, cache)
            steps += n
            if pair[0] != pair[1]:
                visible.append(x)
                if len(visible) == budget:
                    break
    fallback = len(visible) < budget
    if fallback:
        changed = {x for x in DOMAIN if len(set(request(x))) > 1}
        visible = list(dict.fromkeys(visible + select_inputs(changed, plan)))[:budget]
    return dict(xs=" ".join(map(str, visible)), queries=len(cache), scanned=scanned,
                steps=steps, fallback=int(fallback))


def replay():
    for name in PRIOR+EXTRA:
        a, b, entry, target = sources(name)
        effects = analyze(a, b, entry, target)
        old, new = (run(src, target, DOMAIN) for src in (a, b))
        for budget in (1, 3):
            requested = []

            def lookup(arg):
                requested.append(arg)
                return old[arg], new[arg]

            result = prefix(effects, lookup, budget)
            assert result["queries"] == len(requested) == len(set(requested))
            yield dict(name=name, budget=budget, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    rows = list(replay())
    with (HERE/"matrix.csv").open() as f:
        full = {r["name"]: r["pair_xs"].split() for r in csv.DictReader(f)}
    for row in rows:
        assert row["xs"].split() == full[row["name"]][:row["budget"]], row
    if args.out:
        with args.out.open("x", newline="") as out:
            writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    with (args.out or HERE/"lazy.csv").open() as f:
        assert list(csv.DictReader(f)) == [{k: str(v) for k, v in r.items()} for r in rows]
    for budget in (1, 3):
        part = [r for r in rows if r["budget"] == budget]
        print(budget, {k: sum(r[k] for r in part) for k in ("queries", "scanned", "steps", "fallback")})
