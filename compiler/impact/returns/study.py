"""Public P3 return propagation study. The default mode reads published counts only."""
import argparse
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.arguments.diversity import diverse
from impact.arguments.mapping import select_inputs
from impact.guards.study import DOMAIN, INPUTS
from impact.returns.cases import PRIOR, EXTRA, reference, sources
from impact.returns.effects import analyze, choose, predict, rank_bit
from impact.returns.native import run
from impact.returns.traps import verify

METHODS = ("mapped", "diverse", "bit", "pair")


def measure(name):
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    a, b, entry, target = sources(name)
    effects = analyze(a, b, entry, target)
    plan = effects.before

    def target_values(xs):
        old, new = (run(src, target, xs) for src in (a, b))
        return {x: (old[x], new[x]) for x in xs}

    values = target_values(DOMAIN)
    changed = {x for x, (v, w) in values.items() if v != w}
    bit, checks = rank_bit(effects, changed)
    pair, counts = choose(effects, values)
    orders = dict(mapped=select_inputs(changed, plan), diverse=diverse(changed, plan),
                  bit=bit, pair=pair)
    # Choices are final. Only now run consumers and consult reference formulas.
    extras = set(INPUTS) - set(DOMAIN)
    if not plan.reason:
        extras.update(plan.argument_at(x) for x in extras.copy())
        extras.discard(None)
    extra = sorted(extras - set(DOMAIN))
    values.update(target_values(extra))
    for x, result in values.items():
        assert result == tuple(reference(name, x, rev)[0] for rev in (0, 1)), (name, x)
    old, new = (run(src, entry, INPUTS) for src in (a, b))
    affected, observed = set(), set()
    for x in INPUTS:
        _, prior, actual = reference(name, x, 0)
        _, revised, actual2 = reference(name, x, 1)
        assert actual == actual2 and (prior, revised) == (old[x], new[x]), (name, x)
        if not plan.reason:
            assert plan.argument_at(x) == actual, (name, x)
            predicted, _ = predict(effects, x, values)
            if actual is None:
                assert predicted is None and prior == revised
            else:
                assert predicted == (prior, revised), (name, x, predicted)
                if x in DOMAIN and actual in changed:
                    affected.add(x)
        if x in DOMAIN and prior != revised:
            observed.add(x)
    if not plan.reason:
        assert observed <= affected and counts["visible"] == len(observed)
    row = dict(name=name, status="unknown" if plan.reason else "known", changed=len(changed),
               affected="" if plan.reason else len(affected), observed=len(observed),
               extra_targets=len(extra), bit_checks=checks, **counts)
    if plan.reason:
        row["visible"] = ""
    for k, xs in orders.items():
        assert len(set(xs)) == 3 and set(xs) <= set(DOMAIN)
        row[k+"_xs"] = " ".join(map(str, xs))
        for budget in (1, 3):
            row[k+str(budget)] = int(not observed.isdisjoint(xs[:budget]))
    summary = effects.summary()
    for key, obj in (("args", plan.summary()), ("effects", summary)):
        payload = json.dumps(obj, separators=(",", ":"))
        row[key+"_bytes"] = len(payload.encode())
        row[key+"_tokens"] = len(encoder.encode(payload))
    samples = []
    for x in sorted({x for xs in orders.values() for x in xs}):
        item = dict(x=x, output=[old[x], new[x]])
        if not plan.reason:
            item["actual"] = plan.argument_at(x)
            if item["actual"] is not None:
                item["target"] = list(values[item["actual"]])
        samples.append(item)
    return row, dict(summary=summary, samples=samples)


def report(rows):
    for group in (PRIOR[:-1], PRIOR, EXTRA, PRIOR+EXTRA):
        part = [r for r in rows if r["name"] in group]

        def total(key):
            return sum(int(r[key]) for r in part)

        print(len(part), "pairs,", sum(int(r["observed"]) > 0 for r in part), "changes")
        for budget in ("1", "3"):
            print(budget, {k: total(k+budget) for k in METHODS})
        print({k: total(k) for k in ("args_bytes", "effects_bytes", "args_tokens",
                                     "effects_tokens", "bit_checks", "calls", "steps", "extra_targets")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--out", type=Path)
    args.add_argument("--verify", action="store_true")
    args.add_argument("--example", choices=PRIOR+EXTRA)
    opts = parser.parse_args()
    root = opts.out or HERE
    if not __debug__ and (opts.example or opts.out or opts.verify):
        parser.error("verification needs Python assertions")
    if opts.example:
        print(json.dumps(measure(opts.example), indent=2))
    else:
        if opts.out or opts.verify:
            records, evidence = [], {}
            for name in PRIOR+EXTRA:
                row, evidence[name] = measure(name)
                records.append(row)
            stops = verify()
            if opts.out:
                root.mkdir()
                with (root/"matrix.csv").open("x", newline="") as out:
                    writer = csv.DictWriter(out, list(records[0]), lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(records)
                for key, data in (("evidence", evidence), ("traps", stops)):
                    with (root/(key+".json")).open("x") as out:
                        out.write(json.dumps(data, indent=2)+"\n")
            assert json.loads((root/"evidence.json").read_text()) == evidence
            assert json.loads((root/"traps.json").read_text()) == stops
        with (root/"matrix.csv").open() as f:
            rows = list(csv.DictReader(f))
        if opts.out or opts.verify:
            assert rows == [{k: str(v) for k, v in r.items()} for r in records]
        report(rows)
