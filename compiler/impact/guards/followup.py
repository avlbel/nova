"""Exploratory analysis on the same open pairs after the loss miss."""
import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.guards.study import CASES, DOMAIN, execute, extract, select, sources
from trials.rare.play import TASKS, bodies
from trials.tasks import render


def spread(changed, plan):
    if plan.reason:
        raise ValueError(plan.reason)
    picks, seen = [], set()
    for x in sorted(changed):
        for path, terms in plan.routes:
            key = path, tuple(t.text for t in terms)
            if key not in seen and all(t.value(x) for t in terms):
                seen.add(key)
                picks.append(x)
                break
        if len(picks) == 3:
            return picks
    return list(dict.fromkeys(picks + select(changed, plan)))[:3]


def calculate():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    with (HERE/"matrix.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["name"] for r in rows] == CASES
    result = []
    for row in rows:
        name = row["name"]
        before, after, entry, target = sources(name)
        plan = extract(before, after, entry, target)
        a, b = [execute(src, entry, target, False) for src in (before, after)]
        changed = {x for x in DOMAIN if a[x][0] != b[x][0]}
        picks = spread(changed, plan)
        assert len(set(picks)) == 3 and picks[0] == int(row["guard_xs"].split()[0])
        witnesses = [x for x in picks if a[x][1] != b[x][1]]
        obj = dict(name=name, xs=picks, witnesses=witnesses, guard3=int(row["guard3"]))
        if name in TASKS:
            source = render({k: v for k, v in bodies(name).items() if k in ("link", "legacy")})
            payload = json.dumps(plan.summary(), separators=(",", ":"))
            obj["read_tokens"] = len(enc.encode(source))
            obj["summary_tokens"] = len(enc.encode(payload))
            assert obj["summary_tokens"] == int(row["guards_tokens"])
        result.append(obj)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write only to a new file")
    args = parser.parse_args()
    results = calculate()
    path = args.out or HERE/"followup.json"
    if args.out:
        with path.open("x") as f:
            f.write(json.dumps(results, indent=2)+"\n")
    assert results == json.loads(path.read_text())
    for item in results:
        print(item)
    print("guard3", sum(r["guard3"] for r in results),
          "spread3", sum(bool(r["witnesses"]) for r in results))
    for k in ("read_tokens", "summary_tokens"):
        print(k, sum(r.get(k, 0) for r in results))
