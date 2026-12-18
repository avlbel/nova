"""Measure probe selection with argument substitution. Default: read saved tables."""
import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.arguments.cases import TASKS, CASES, sources, reference
from impact.arguments.mapping import inverse, select_inputs
from impact.guards.extract import extract
from impact.guards.followup import spread
from impact.guards.study import DOMAIN, INPUTS, execute, select

METHODS = ("direct", "previous", "mapped")


def verify_execution(name, src, entry, target, new, plans):
    normal = execute(src, entry, target, False)
    counted = execute(src, entry, target, True, capture=True)
    for x in INPUTS:
        v, result, arg = reference(name, x, new)
        assert normal[x] == (v, result, 0), (name, new, x, normal[x])
        assert counted[x] == (v, result, int(arg is not None), arg or 0), (name, new, x, counted[x])
        for p in plans:
            if not p.reason:
                assert p.reaches(x) == (arg is not None), (name, new, x)
                assert p.argument_at(x) == arg, (name, new, x, arg)
    return normal, counted


def verify_inverse(plan, value):
    inv = inverse(plan, value)
    if inv["status"] == "unknown":
        return inv
    for x in INPUTS:
        member = False
        if inv["status"] == "known":
            residue = x % inv["period"] if inv["period"] else x
            member = inv["first"] <= residue <= inv["last"]
        assert member == (plan.argument_at(x) == value)
    return inv


def measure(name):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    before, after, entry, target = sources(name)
    old = extract(before, after, entry, target)
    plan = extract(before, after, entry, target, arguments=True)
    (a, counts), (b, _) = [verify_execution(name, src, entry, target, i, (old, plan))
                            for i, src in enumerate((before, after))]
    changed = {x for x in DOMAIN if a[x][0] != b[x][0]}
    direct = select(changed)
    orders = dict(direct=direct, previous=direct if old.reason else spread(changed, old),
                  mapped=select_inputs(changed, plan))
    # Only the target difference set and the static plans are passed to selectors.
    called = {x for x in DOMAIN if counts[x][2]}
    affected = {x for x in called if a[counts[x][3]][0] != b[counts[x][3]][0]}
    observed = {x for x in DOMAIN if a[x][1] != b[x][1]}
    assert observed <= affected
    if not plan.reason:
        assert affected == {x for x in DOMAIN if plan.argument_at(x) in changed}
    row = dict(name=name, old=old.summary()["status"], new=plan.summary()["status"],
               changed=len(changed), called=len(called), affected=len(affected),
               observed=len(observed), masked=len(affected - observed))
    for k, xs in orders.items():
        assert len(set(xs)) == 3 and set(xs) <= set(DOMAIN)
        row[k+"_xs"] = " ".join(map(str, xs))
        for budget in (1, 3):
            row[k+str(budget)] = int(not observed.isdisjoint(xs[:budget]))
    for k, summary in (("old", old.summary()), ("new", plan.summary())):
        payload = json.dumps(summary, separators=(",", ":"))
        row[k+"_bytes"] = len(payload.encode())
        row[k+"_tokens"] = len(enc.encode(payload))
    value = min(changed)
    samples = sorted({x for order in orders.values() for x in order} | set(sorted(observed)[:1]))
    evidence = dict(summary=plan.summary(), argument=value, preimage=verify_inverse(plan, value),
                    samples=[dict(x=x, actual=counts[x][3] if x in called else None,
                                  output=[a[x][1], b[x][1]]) for x in samples])
    return row, evidence


def report(rows):
    for group in (list(TASKS), CASES[len(TASKS):], CASES):
        part = [r for r in rows if r["name"] in group]
        print(len(part), "pairs,", sum(int(r["observed"]) > 0 for r in part), "regressions")
        for key in ("old", "new"):
            print(key, "known", sum(r[key] == "known" for r in part),
                  "tokens", sum(int(r[key+"_tokens"]) for r in part))
        for n in ("1", "3"):
            print(n, "probe(s)", {k: sum(int(r[k+n]) for r in part) for k in METHODS})
            for a, b in ((0, 1), (1, 0)):
                print("previous", a, "mapped", b,
                      [r["name"] for r in part if (int(r["previous"+n]), int(r["mapped"+n])) == (a, b)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--out", type=Path, help="write only into a new directory")
    args.add_argument("--verify", action="store_true")
    args.add_argument("--example", choices=CASES)
    opts = parser.parse_args()
    root = opts.out or HERE
    if opts.example:
        print(json.dumps(measure(opts.example), indent=2))
    else:
        if opts.out or opts.verify:
            records, evidence = [], {}
            for name in CASES:
                row, evidence[name] = measure(name)
                records.append(row)
            if opts.out:
                root.mkdir()
                with (root/"matrix.csv").open("x", newline="") as out:
                    writer = csv.DictWriter(out, list(records[0]), lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(records)
                (root/"evidence.json").write_text(json.dumps(evidence, indent=2)+"\n")
            assert json.loads((root/"evidence.json").read_text()) == evidence
        with (root/"matrix.csv").open() as f:
            rows = list(csv.DictReader(f))
        if opts.out or opts.verify:
            assert rows == [{k: str(v) for k, v in r.items()} for r in records]
        report(rows)
