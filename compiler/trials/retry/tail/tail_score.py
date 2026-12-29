"""Replay Wallet measurements and apply the numerical gates separately to each loop."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction
from itertools import permutations, product
import json
from pathlib import Path
import re
from statistics import median, quantiles

from tail_meter import (tasks, CC, ARMS, COMPILE, SEEDS, keys, schedule, orders,
                        reference, table, save_csv, prior)

C, NOVA = ARMS[:2], ARMS[2:]
COUNT, BASE = 24, "base"
BLOCKS, PARTS = range(6), ("short", "wide")
PAIRS = (("inplace", "inplace"), ("inplace", "value"), *product(C, NOVA), ("base", "join"))
COST = "seed round group task cc block name position ns object".split()
BUILD = "task cc block name seed emit_ns sha bytes text unit_ns source exports public object".split()
WARM = "task cc block name part seed ns wall kib".split()
PAIR = "seed round task cc block part a b order a_ns b_ns a_wall b_wall a_kib b_kib".split()
LOW, HIGH, LIMIT = Fraction(95, 100), Fraction(105, 100), Fraction(110, 100)


def environment(folder):
    meta = json.loads((folder/"env.json").read_text())
    assert meta["affinity"] == [0] and meta["cpu"]
    assert "Linux" in meta["platform"] and "x86_64" in meta["platform"]
    assert re.search(r"\b14\.2\b", meta["tools"]["gcc"])
    assert re.search(r"\b19\.1\.7\b", meta["tools"]["clang"])
    assert meta["flags"] == ["-std=c11", "-O3", "-march=native", "-DNOVA_CAP=16384"]
    assert datetime.fromisoformat(meta["start"]) < datetime.fromisoformat(meta["end"])
    return tuple(meta[k] for k in ("cpu", "tools", "platform", "python", "flags"))


def check_row(row, fields, expected):
    assert list(row) == fields
    assert list(row.values())[:len(expected)] == list(map(str, expected)), expected


def costs(folder, refs):
    rows, summary = [], []
    samples = defaultdict(list)
    for seed in COMPILE:
        groups = defaultdict(dict)
        positions, neighbours = Counter(), Counter()
        for row, line in zip(table(folder/f"times-{seed}.csv"), orders(seed), strict=True):
            check_row(row, COST, line)
            _, i, _, t, cc, b, name, j = line
            assert row["object"] == refs[t, cc, b, name]["object"] and int(row["ns"]) > 0
            group = groups[t, cc, b, i]
            assert name not in group and len(group) == j
            if j:
                neighbours[t, cc, b, next(reversed(group)), name] += 1
            positions[t, cc, b, name, j] += 1
            group[name] = int(row["ns"])
            samples[t, cc, name].append(group[name])
        assert positions == Counter(product(tasks, CC, BLOCKS, NOVA, range(4)))
        assert neighbours == Counter((*k, x, y) for k in product(tasks, CC, BLOCKS)
                                     for x, y in permutations(NOVA, 2))
        for t, cc, b in product(tasks, CC, BLOCKS):
            square = [groups[t, cc, b, i] for i in range(4)]
            assert all(set(g) == set(NOVA) for g in square)
            for name in NOVA:
                text = refs[t, cc, b, name]["text"]
                rows.append(dict(task=t, cc=cc, block=b, seed=seed, name=name,
                                 ns=median(g[name] for g in square),
                                 ratio=median(Fraction(g[name], g["stock"]) for g in square),
                                 to_base=median(Fraction(g[name], g[BASE]) for g in square),
                                 text=text, size=Fraction(text, refs[t, cc, b, "stock"]["text"]),
                                 size_to_base=Fraction(text, refs[t, cc, b, BASE]["text"])))
    for k in product(tasks, CC, NOVA):
        t, cc, name = k
        times = samples[k]
        group = [r for r in rows if (r["task"], r["cc"], r["name"]) == k]
        assert len(group) == 12 and len(times) == 48
        summary.append(dict(task=t, cc=cc, name=name, ms=median(times)/1e6,
                            mid=median(r["ratio"] for r in group), worst=max(r["ratio"] for r in group),
                            base_mid=median(r["to_base"] for r in group),
                            base_worst=max(r["to_base"] for r in group),
                            size=max(r["size"] for r in group),
                            size_to_base=max(r["size_to_base"] for r in group)))
    return rows, summary


def measurement(row, prefix, rss):
    ns, wall, kib = (int(row[prefix + f]) for f in ("ns", "wall", "kib"))
    assert 0 < ns <= wall and kib >= 0
    rss.append(kib)
    return ns


def execution(folder, refs, history, *, candidate="join"):
    assert set(history) == {k for k in refs if k[-1] != candidate}
    series, rss, binaries, builds = defaultdict(list), defaultdict(list), {}, {}
    for seed in SEEDS:
        for k, r in zip(keys(), table(folder/f"builds-{seed}.csv"), strict=True):
            check_row(r, BUILD, (*k, seed))
            assert all(r[f] == str(refs[k][f]) for f in ("source", "object", "exports", "text", "public"))
            assert all(int(r[f]) > 0 for f in ("bytes", "emit_ns", "unit_ns"))
            assert re.fullmatch("[0-9a-f]{64}", r["sha"])
            binary = r["sha"], r["bytes"]
            if k in history:
                assert binary == (history[k]["sha"], history[k]["bytes"])
            assert binaries.setdefault(k, binary) == binary
            builds[seed, k] = r
        warm = table(folder/f"warm-{seed}.csv")
        for (k, part), r in zip(product(keys(), PARTS), warm, strict=True):
            check_row(r, WARM, (*k, part, seed))
            measurement(r, "", rss[seed, part, k])
        for r, line in zip(table(folder/f"pairs-{seed}.csv"), schedule(seed), strict=True):
            check_row(r, PAIR, line)
            _, i, t, cc, b, part, a, n, order = line
            an = measurement(r, "a_", rss[seed, part, (t, cc, b, a)])
            bn = measurement(r, "b_", rss[seed, part, (t, cc, b, n)])
            series[t, cc, b, part, seed, a, n].append((i, order, an, bn, Fraction(bn, an)))
    expected = [(*k, a, n) for k in product(tasks, CC, BLOCKS, PARTS, SEEDS) for a, n in PAIRS]
    assert set(series) == set(expected)
    rows = []
    for k in expected:
        t, cc, b, part, seed, a, n = k
        samples = series[k]
        assert [x[0] for x in samples] == list(range(COUNT))
        assert Counter(x[1] for x in samples) == {"AB": COUNT//2, "BA": COUNT//2}
        q25, mid, q75 = quantiles([x[4] for x in samples], method="inclusive")
        usage = rss[seed, part, (t, cc, b, n)]
        unit = builds[seed, (t, cc, b, n)]
        rows.append(dict(task=t, cc=cc, block=b, part=part, seed=seed, base=a, name=n,
                         q25=q25, ratio=mid, q75=q75,
                         AB=median(x[4] for x in samples if x[1] == "AB"),
                         BA=median(x[4] for x in samples if x[1] == "BA"),
                         a_ns=median(x[2] for x in samples), b_ns=median(x[3] for x in samples),
                         peak=max(usage), missing=usage.count(0), bytes=int(unit["bytes"]),
                         unit_ns=int(unit["unit_ns"]), emit_ns=int(unit["emit_ns"])))
    ratios = {k: row["ratio"] for k, row in zip(expected, rows, strict=True)}
    for (*group, a, n), row in zip(expected, rows, strict=True):
        row["to_stock"] = row["ratio"]/ratios[(*group, a, "stock")] if a in C else ""
    return rows


def summarize(rows, direct):
    for t, cc, n in product(tasks, CC, ("join",) if direct else ARMS):
        group = [r for r in rows if (r["task"], r["cc"], r["name"]) == (t, cc, n)
                 and (r["base"] == "base") == direct]
        assert len(group) == (24 if direct or n in C else 48)
        ratios = [r["ratio"] for r in group]
        limit = HIGH if direct else LIMIT
        summary = dict(task=t, cc=cc, name=n, n=len(group), low=min(ratios),
                       mid=median(ratios), worst=max(ratios), above=sum(x > limit for x in ratios),
                       AB=max(r["AB"] for r in group), BA=max(r["BA"] for r in group),
                       peak=max(r["peak"] for r in group), missing=any(r["missing"] for r in group))
        if not direct:
            for a in C:
                summary[a] = max((r["ratio"] for r in group if r["base"] == a), default="")
            summary.update(to_stock=max(r["to_stock"] for r in group),
                           above_half=sum(r["to_stock"] > Fraction(1, 2) for r in group),
                           unit_ms=median(r["unit_ns"] for r in group)/1e6,
                           emit_ms=median(r["emit_ns"] for r in group)/1e6,
                           bytes=max(r["bytes"] for r in group))
        yield summary


def decision(rows, overview, direct, build, *, candidate="join", gain_at=None):
    result = {}
    for t in tasks:
        controls = [r["ratio"] for r in rows if r["task"] == t and r["base"] == r["name"]]
        assert len(controls) == 48
        arms = [r for r in overview if r["task"] == t]
        bad = sum(not LOW <= x <= HIGH for x in controls)
        peak = max(r["peak"] for r in arms)
        rss = peak <= 32768 and not any(r["missing"] for r in arms)
        pairs, times, prices = ([r for r in data if r["task"] == t and r["name"] == candidate]
                                for data in (direct, overview, build))
        assert all(Counter(r["cc"] for r in group) == Counter(CC) for group in (pairs, times, prices))
        effect = all((gain_at is not None and (t,r["cc"])!=gain_at or r["mid"] <= LOW)
                     and r["worst"] <= HIGH for r in pairs)
        hypothesis = effect and rss and not bad
        gates = dict(both_c=all(r["worst"] <= LIMIT for r in times),
                     half=all(r["to_stock"] <= Fraction(1, 2) for r in times),
                     build=all(r["worst"] <= 2 for r in prices),
                     size=all(r["size"] <= Fraction(3, 2) for r in prices))
        result[t] = dict(self_low=float(min(controls)), self_high=float(max(controls)),
                         controls=bad, peak=peak, rss=rss, direct=effect, hypothesis=hypothesis,
                         **gates, all_pass=hypothesis and all(gates.values()))
    return result


def process(checks, runs, timings, out):
    refs = reference(checks)
    assert Counter(refs.keys()) == Counter(keys()) == Counter(product(tasks, CC, BLOCKS, ARMS))
    for k, r in refs.items():
        assert r["public"] == (1 if k[-1] in C else 26) and r["text"] > 0
        assert all(re.fullmatch("[0-9a-f]{64}", r[f]) for f in ("source", "object", "exports"))
    assert any(refs[t, cc, b, "base"]["object"] != refs[t, cc, b, "join"]["object"]
               for t, cc, b in product(tasks, CC, BLOCKS))
    assert environment(runs) == environment(timings)
    prices, build = costs(runs, refs)
    rows = execution(timings, refs, prior())
    overview, direct = (list(summarize(rows, d)) for d in (False, True))
    result = decision(rows, overview, direct, build)
    out.mkdir()
    for name, records in (("costs", prices), ("build", build), ("cells", rows),
                          ("overview", overview), ("direct", direct)):
        # Round only for display. Tests at the thresholds use the exact ratios.
        save_csv(out/(name + ".csv"), [{k: float(v) if isinstance(v, Fraction) else v
                                        for k, v in r.items()} for r in records])
    (out/"result.json").write_text(json.dumps(result, sort_keys=True, indent=1) + "\n")
    return result


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("checks", "runs", "timings", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    print(json.dumps(process(args.checks, args.runs, args.timings, args.out), sort_keys=True))
