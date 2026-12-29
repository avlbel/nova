"""Validate the saved Williams design and summarize the two costs without a compiler."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import permutations, product
import json
from pathlib import Path
from statistics import median

from build_cost import (ARMS, CC, COLUMNS, KEYS, LEVELS, SEEDS, TASKS, checks,
                        match_environment, metadata, schedule)
from records import save_csv, table

METRICS = ("emit_ns", "unit_ns")
RATIOS = [(arm, "stock") for arm in ARMS[1:]] + [(arm, "targeted") for arm in LEVELS]


def validate(controls, runs):
    certified = checks(controls)
    match_environment(metadata(controls), metadata(runs))
    groups, orders, rounds = defaultdict(dict), defaultdict(set), defaultdict(Counter)
    for seed in SEEDS:
        positions, neighbours = defaultdict(Counter), defaultdict(Counter)
        rows = table(runs / f"times-{seed}.csv")
        for row, expected in zip(rows, schedule(seed), strict=True):
            assert list(row) == COLUMNS and list(row.values())[:9] == list(map(str, expected))
            _, r, _, t, cc, b, order, j, name = expected
            ref = certified[t, cc, b, name]
            assert all(row[k] == str(ref[k]) for k in ("source", "object", "text"))
            assert all(int(row[k]) > 0 for k in METRICS)
            group = groups[t, cc, b, seed, r, order]
            labels = order.split("+")
            assert name not in group and labels[j] == name
            group[name] = row
            positions[t, cc, b][j, name] += 1
            if j:
                neighbours[t, cc, b][labels[j - 1], name] += 1
            else:
                orders[t, cc, b].add(order)
                rounds[t, cc, seed, r][order] += 1
        for key in KEYS:
            assert positions[key] == Counter(product(range(4), ARMS))
            assert neighbours[key] == Counter(permutations(ARMS, 2))
    assert len(groups) == 192 and all(set(g) == set(ARMS) for g in groups.values())
    assert all(len(orders[k]) == 8 for k in KEYS)
    assert all(sorted(counts.values()) == [1, 1, 2, 2] for counts in rounds.values())
    return groups


def quartets(groups):
    for (t, cc, b, seed, r, order), group in sorted(groups.items()):
        for metric in METRICS:
            times = {n: int(group[n][metric]) for n in ARMS}
            ratios = {a + "_" + b: times[a] / times[b] for a, b in RATIOS}
            yield dict(task=t, cc=cc, block=b, seed=seed, round=r, order=order,
                       metric=metric, **times, **ratios)


def summary(rows, groups):
    for t, cc, metric in product(TASKS, CC, METRICS):
        cases = [g for k, g in groups.items() if k[:2] == (t, cc)]
        series = [r for r in rows if (r["task"], r["cc"], r["metric"]) == (t, cc, metric)]
        assert len(cases) == len(series) == 48
        for name in ARMS:
            duration = median(r[name] for r in series)
            yield dict(task=t, cc=cc, metric=metric, arm=name, n=len(series), ms=duration / 1e6,
                       cost=duration / median(r["stock"] for r in series),
                       paired=median(r[name] / r["stock"] for r in series),
                       to_targeted=median(r[name] / r["targeted"] for r in series),
                       text=median(int(g[name]["text"]) for g in cases),
                       size=max(int(g[name]["text"]) / int(g["stock"]["text"]) for g in cases))


def medians(rows, fields, count):
    index = defaultdict(list)
    for row in rows:
        index[tuple(row[k] for k in fields)].append(row)
    for key, group in sorted(index.items()):
        assert len(group) == count
        ratios = {a + "_" + b: median(r[a + "_" + b] for r in group) for a, b in RATIOS}
        yield dict(zip(fields, key), n=count, **ratios)


def decision(cells, overview):
    report = {}
    for task, cc, name in product(TASKS, CC, LEVELS):
        def match(row):
            return (row["task"], row["cc"], row["metric"]) == (task, cc, "unit_ns")
        selected, = (r for r in overview if match(r) and r["arm"] == name)
        values = [r for r in cells if match(r)]
        assert len(values) == 12
        relative = max(r[name + "_targeted"] for r in values)
        report["-".join((task, cc, name))] = dict(
            build=selected["cost"] <= 2, size=selected["size"] <= 1.5,
            always_lower=relative < 1, worst_to_targeted=relative,
            worst_to_stock=max(r[name + "_stock"] for r in values))
    return report


def process(controls, runs, out):
    groups = validate(controls, runs)
    rows = list(quartets(groups))
    overview = list(summary(rows, groups))
    axes = ("task", "cc", "metric")
    cells = list(medians(rows, axes + ("block", "seed"), 4))
    orders = list(medians(rows, axes + ("order",), 6))
    report = json.dumps(decision(cells, overview), sort_keys=True, indent=1)
    out.mkdir()
    for title, source in (("quartets", rows), ("overview", overview), ("cells", cells), ("orders", orders)):
        save_csv(out / (title + ".csv"), source)
    (out / "result.json").write_text(report + "\n")
    return report


if __name__ == "__main__":
    p = ArgumentParser()
    for key in ("checks", "runs", "output"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(process(args.checks, args.runs, args.output))
