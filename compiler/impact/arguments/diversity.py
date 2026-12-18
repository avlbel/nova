"""Exploratory comparison on the same fixtures, plus a consumer-dependent control."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.arguments.cases import CASES, sources
from impact.arguments.mapping import extract, select_inputs
from impact.guards.study import DOMAIN, INPUTS, execute
from trials.tasks import render


def diverse(changed, plan):
    prior = select_inputs(changed, plan)
    if plan.reason:
        return prior
    routes, values = set(), set()
    first, rest = [], []
    for x in DOMAIN:
        call = plan.call_at(x)
        if call is None or call[1] not in changed:
            continue
        i, actual = call
        if i not in routes:
            first.append(x)
            routes.add(i)
            values.add(actual)
        else:
            rest.append((x, actual))
    for x, actual in rest:
        if len(first) >= 3:
            break
        if actual not in values:
            first.append(x)
            values.add(actual)
    return list(dict.fromkeys(first + prior))[:3]


def control():
    def source(body):
        return render(dict(core=body, output="return core(x / 4) * (x % 4)"))
    return (source("return x % 32"), source("if x % 32 < 4 { return x % 32 + 1 }\nreturn x % 32"),
            "output", "core")


def measure(name):
    old, new, entry, target = control() if name == "factor" else sources(name)
    p = extract(old, new, entry, target, arguments=True)
    a, b = [execute(src, entry, target, False) for src in (old, new)]
    if name == "factor":
        for data, rev in ((a, 0), (b, 1)):
            for x in INPUTS:
                v, w = x & 31, (x >> 2) & 31
                assert data[x] == (v + rev*(v < 4), (w + rev*(w < 4)) * (x & 3), 0)
                assert p.argument_at(x) == x >> 2
    changed = {x for x in DOMAIN if a[x][0] != b[x][0]}
    prior = select_inputs(changed, p)
    extra = diverse(changed, p)
    assert prior[0] == extra[0] and len(set(extra)) == 3
    def describe(xs):
        return dict(xs=xs, arguments=None if p.reason else [p.argument_at(x) for x in xs],
                    found=[x for x in xs if a[x][1] != b[x][1]])
    return dict(name=name, mapped=describe(prior), diverse=describe(extra))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    rows = [measure(name) for name in [*CASES, "factor"]]
    if args.out:
        with args.out.open("x") as f:
            f.write(json.dumps(rows, indent=2)+"\n")
    assert rows == json.loads((args.out or HERE/"diversity.json").read_text())
    for k in ("mapped", "diverse"):
        print(k, "found on original pairs", sum(bool(r[k]["found"]) for r in rows[:-1]))
    for row in rows:
        if bool(row["mapped"]["found"]) != bool(row["diverse"]["found"]):
            print(row)
