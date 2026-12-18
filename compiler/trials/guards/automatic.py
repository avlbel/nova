"""Blind to agent answers. Apply the three unchanged selectors of #71."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.guards.followup import spread
from impact.guards.study import DOMAIN, execute, extract, select
from trials.guards.play import TASKS, bodies
from trials.guards.oracle import REPAIRS, expected
from trials.tasks import render


def measure(name):
    old, new = (render(bodies(name, flag)) for flag in (False, True))
    plan = extract(old, new, "legacy", "unit")
    a, b = [execute(src, "legacy", "unit", False) for src in (old, new)]
    changed = {x for x in DOMAIN if a[x][0] != b[x][0]}
    base = select(changed)
    orders = {"base": base,
              "guard": base if plan.reason else select(changed, plan),
              "spread": base if plan.reason else spread(changed, plan)}
    assert all(len(set(xs)) == 3 and set(xs) <= set(DOMAIN) for xs in orders.values())
    output = {x for x in DOMAIN if a[x][1] != b[x][1]}
    assert bool(output) == (name in REPAIRS)
    assert all(a[x][1] == expected(name, x)[1] for x in DOMAIN)
    return dict(name=name, summary=plan.summary(), changed=len(changed), output=len(output),
                overlap=len(changed & output), orders=orders,
                witnesses={k: [x for x in xs if x in output] for k, xs in orders.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write only to a new file")
    args = parser.parse_args()
    rows = [measure(name) for name in TASKS]
    path = args.out or HERE/"automatic.json"
    if args.out:
        with path.open("x") as out:
            out.write(json.dumps(rows, indent=2)+"\n")
    assert rows == json.loads(path.read_text())
    for r in rows:
        print(r["name"], r["summary"]["status"], r["output"], r["overlap"], r["witnesses"])
    for k in ("base", "guard", "spread"):
        print(k, sum(bool(r["witnesses"][k]) for r in rows), "/", len(REPAIRS))
