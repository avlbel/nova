"""Recompute paired medians and expose controls and order sensitivity per input size."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from itertools import product
import json
from pathlib import Path
from statistics import median


def rows(root, file):
    with (root / file).open(newline="") as src:
        return list(csv.DictReader(src))


def spread(values):
    return f"{min(values):.5f}..{max(values):.5f}"


def review(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"]) == (312027, 64)
    cases, tools = ("sensor", "stream"), ("gcc", "clang")
    layouts = ("original", "reverse", "grouped")
    sizes = {31: 65536, 1024: 4096, 8191: 512, 1000000: 7}
    pairs = [("c", b) for b in ("c", "two", "cpp", "rust", "go", "goose", "base", "ir", "owner")]
    pairs += [("base", "base"), ("owner", "owner"), ("two", "owner"), ("base", "owner"), ("ir", "owner")]
    controls = []
    builds = rows(root, "builds.csv")
    assert len(builds) == 36
    names = {b for _, b in pairs}
    assert {(b["case"], b["tool"], b["mode"]) for b in builds} == set(product(cases, tools, names))
    for b in builds:
        print("build", b["case"], b["tool"], b["mode"], b["size"], f'{int(b["ns"])/1e6:.3f}')
    groups = defaultdict(list)
    positions = set()
    for r in rows(root, "timing.csv"):
        key = int(r["round"]), int(r["position"])
        assert key not in positions
        positions.add(key)
        group = tuple(r[k] for k in ("case", "tool", "order", "a", "b"))
        t, u, p, q = (int(r[k]) for k in ("ns_a", "ns_b", "peak_a", "peak_b"))
        assert min(t, u, p, q) > 0
        groups[group].append((u/t, u, q, int(r["flip"]), key[0]))
    assert len(groups) == 672 and positions == set(product(range(64), range(672)))
    print("case tool n a b ratio_AB/BA_pooled AB BA b_ms max_peak_b_KiB")
    for case, tool, n, (a, b) in product(cases, tools, sizes, pairs):
        result, ab, ba, calls, peaks = [], [], [], [], []
        for layout in layouts:
            xs = groups[case, tool, f"{n}-{layout}", a, b]
            assert {x[4] for x in xs} == set(range(64)) and len(xs) == 64
            assert Counter(x[3] for x in xs) == {0: 32, 1: 32}
            ratio = median(x[0] for x in xs)
            if a == b and not .95 <= ratio <= 1.05:
                controls.append((case, tool, n, layout, a, ratio))
            result.append(ratio)
            ab.append(median(x[0] for x in xs if x[3] == 0))
            ba.append(median(x[0] for x in xs if x[3] == 1))
            calls.append(median(x[1] for x in xs)/sizes[n]/1e6)
            peaks.extend(x[2] for x in xs)
        print(case, tool, n, a, b, spread(result), spread(ab), spread(ba), spread(calls), max(peaks))
    print("control exceptions", len(controls))
    for *key, ratio in controls:
        print("control", *key, f"{ratio:.6f}")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("root", type=Path)
    review(opt.parse_args().root)
