"""Descriptive paired differences on saved runs. Does not execute any test program."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read
from impact.mixture.cases import NOISE, SHAPES, BODIES
from impact.mixture.study import COUNT, LIMITS, METHODS, verify_inputs


def dataset(cap):
    verify_inputs()
    meta = read(HERE/"manifest.csv")
    tasks = read(HERE/"tasks.csv")
    data = read(HERE/"matrix.csv")
    assert len(meta) == len(tasks) == COUNT and len(data) == COUNT*len(LIMITS)
    rows = [r for r in data if int(r["cap"]) == cap]
    assert len(rows) == COUNT
    unique, cases = {}, {}
    for i, (src, task, row) in enumerate(zip(meta, tasks, rows)):
        assert int(src["number"]) == int(task["number"]) == int(row["number"]) == i
        assert all(src[k] == task[k] for k in ("family", "shape", "noise"))
        assert int(task["changed"]) <= int(task["candidates"]) <= int(task["reachable"])
        assert min(cap, int(task["reachable"])) == int(row["queries"])
        for m in METHODS:
            assert 0 < int(row[m+"_batches"]) <= 2
            assert int(row[m+"_forecast"]) <= int(row[m+"_found1"]) <= int(row[m+"_found3"])
            assert int(row[m+"_found3"]) <= bool(int(task["observed"]))
        cases[i] = {**task, **row}
        first = unique.setdefault((src["before"], src["after"]), i)
        # orders_sha256 includes the row label. Compare data columns here and
        # replay the complete labeled transcripts separately with --duplicates.
        assert all(row[k] == rows[first][k] for k in row if k != "number")
        assert all(task[k] == tasks[first][k] for k in task if k not in ("number", "orders_sha256"))
    return cases, set(unique.values())


def differences(cases, ids, field="forecast"):
    hits = {m: {i for i in ids if int(cases[i][m+"_"+field])} for m in METHODS}
    union = set.union(*(hits[m] for m in METHODS[:3]))
    yield len(ids)
    yield sum(bool(int(cases[i]["observed"])) for i in ids)
    yield from (len(hits[m]) for m in METHODS)
    yield len(hits["split"] - hits["packed"])
    yield len(hits["packed"] - hits["split"])
    yield len(hits["split"] - union)
    yield len(union - hits["split"])
    yield sum(int(cases[i]["split_batches"])-1 for i in ids)


def report(cap):
    cases, unique = dataset(cap)
    ids = set(cases)
    print("B", cap, "pairs changes", *METHODS, "+packed -packed +union -union extra")
    print("all", *differences(cases, ids))
    print("unique", *differences(cases, unique))
    for k, labels in (("noise", NOISE), ("shape", SHAPES), ("family", BODIES)):
        for label in labels:
            sub = {i for i in ids if cases[i][k] == label}
            print(label, *differences(cases, sub))
    print("same base key, quiet vs noise (gains/losses)", *METHODS)
    for offset, level in enumerate(NOISE[1:], 1):
        compare = []
        for m in METHODS:
            baseline, variant = set(), set()
            for n in range(0, COUNT, 4):
                first, other = cases[n], cases[n+offset]
                assert first["noise"] == "quiet" and other["noise"] == level
                assert first["observed"] == other["observed"]
                if int(first[m+"_forecast"]):
                    baseline.add(n)
                if int(other[m+"_forecast"]):
                    variant.add(n)
            compare.append(f"{len(variant-baseline)}/{len(baseline-variant)}")
        print(level, *compare)
    for field in ("found1", "found3"):
        print(field, *differences(cases, ids, field))
    print("method queries batches outside evaluated steps")
    for m in METHODS:
        print(m, sum(int(r["queries"]) for r in cases.values()),
              *(sum(int(r[m+"_"+name]) for r in cases.values())
                for name in ("batches", "outside", "evaluated", "steps")))
    for mode in METHODS[:-1]:
        gains = [n for n, r in cases.items() if int(r["split_forecast"]) > int(r[mode+"_forecast"])]
        losses = [n for n, r in cases.items() if int(r["split_forecast"]) < int(r[mode+"_forecast"])]
        print("split vs", mode, "gains", len(gains), gains[:5], "losses", len(losses), losses[:5])


def duplicates():
    from impact.mixture.study import measure, corpus
    meta = read(HERE/"manifest.csv")
    tasks = read(HERE/"tasks.csv")
    programs = list(corpus())
    groups = {}
    for i, r in enumerate(meta):
        groups.setdefault((r["before"], r["after"]), []).append(i)
    for ids in groups.values():
        if len(ids) == 1:
            continue
        records = []
        for n in ids:
            info, _, transcripts = measure(programs[n])
            assert info["orders_sha256"] == tasks[n]["orders_sha256"]
            assert all(row.pop("name") == str(n) for row in transcripts)
            records.append(transcripts)
        assert all(item == records[0] for item in records)
        print("identical orders and probes", ids)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cap", type=int, choices=LIMITS, default=64)
    parser.add_argument("--duplicates", action="store_true", help="execute and compare duplicate pairs")
    args = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    if args.duplicates:
        verify_inputs()
        duplicates()
    else:
        report(args.cap)
