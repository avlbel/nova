"""Explain the observed misses on a complete common period, after submissions."""
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.engine import run
from trials.rare.play import TASKS, bodies
from trials.tasks import render


def changes(name, xs):
    old, new = bodies(name, False), bodies(name)
    probes = [(fn, x, 0) for fn in ("unit", "legacy") for x in xs]
    baseline = run(render(old), list(old), probes)["fail"]
    values = {(fn, x): v for fn, x, _, v in baseline}
    cases = [(fn, x, values.get((fn, x), 0)) for fn, x, _ in probes]
    failures = run(render(new), list(new), cases)["fail"]
    return {fn: {x for f, x, _, _ in failures if f == fn} for fn in ("unit", "legacy")}


def report():
    logs = json.loads((HERE/"sessions.json").read_text())
    with (HERE/"scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    print("task changed_unit changed_legacy | before: hit_unit/hit_legacy | after: hit_unit/hit_legacy | reads | releases")
    for name in TASKS:
        group = [r for r in rows if r["task"] == name]
        period = changes(name, range(2048))
        selections = {r["seat"]: json.loads(logs[r["seat"]][1]["raw"])[name]
                      for r in group if r["mode"] != "local"}
        actual = changes(name, sorted({x for xs in selections.values() for x in xs}))
        for r in group:
            assert actual["legacy"].isdisjoint(selections.get(r["seat"], [])) == bool(int(r["assigned_ok"]))
        counts = []
        for mode in ("before", "after"):
            batch = [selections[r["seat"]] for r in group if r["mode"] == mode]
            counts.append("/".join(str(sum(not diff.isdisjoint(xs) for xs in batch))
                                   for diff in actual.values()))
        print(name, len(period["unit"]), len(period["legacy"]), *counts,
              "".join(r["seat"] for r in group if int(r["read"])) or "-",
              "".join(r["seat"] for r in group if int(r["approved"])) or "-")


if __name__ == "__main__":
    report()
