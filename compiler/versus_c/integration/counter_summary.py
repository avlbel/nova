"""Recompute 1152 medians from integer measurements and check the paired report."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
from statistics import median

from owner_summary import rows


def review(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"]) == (315027, 96)
    cases, tools = ("sensor", "stream"), ("gcc", "clang")
    layouts = ("original", "reverse", "grouped", "partition")
    sizes = {31: 65536, 1024: 4096, 8191: 512, 1000000: 7}
    modes = ("c", "two", "cpp", "rust", "go", "goose", "base", "ir", "count", "fused", "owner", "counter")
    pairs = [("c", b) for b in modes] + [
        ("owner", "owner"), ("counter", "counter"), ("owner", "counter"),
        ("count", "counter"), ("ir", "count"), ("owner", "fused")]
    builds = rows(root, "builds.csv")
    assert len(builds) == 48
    assert {(b["case"], b["tool"], b["mode"]) for b in builds} == set(product(cases, tools, modes))
    groups = defaultdict(list)
    positions = set()
    for r in rows(root, "timing.csv"):
        key = int(r["round"]), int(r["position"])
        assert key not in positions
        positions.add(key)
        group = tuple(r[k] for k in ("case", "tool", "order", "a", "b"))
        t, u, p, q = (int(r[k]) for k in ("ns_a", "ns_b", "peak_a", "peak_b"))
        assert min(t, u, p, q) > 0
        groups[group].append((u/t, t, u, p, q, int(r["flip"]), key[0]))
    assert len(groups) == 1152 and positions == set(product(range(96), range(1152)))
    report = {}
    for line in (root / "report.txt").read_text().splitlines()[1:]:
        fields = line.split()
        key = tuple(fields[:5])
        assert key not in report
        report[key] = fields
    assert report.keys() == groups.keys()
    print("case tool order a b ratio AB BA ms_a ms_b peak_a peak_b")
    controls = []
    main = []
    for case, tool, n, layout, (a, b) in product(cases, tools, sizes, layouts, pairs):
        key = case, tool, f"{n}-{layout}", a, b
        xs = groups[key]
        assert [x[6] for x in xs] == list(range(96))
        assert Counter(x[5] for x in xs) == {0: 48, 1: 48}
        ratios = [median(x[0] for x in xs if flip is None or x[5] == flip) for flip in (None, 0, 1)]
        times = [median(x[i] for x in xs)/sizes[n]/1e6 for i in (1, 2)]
        peaks = [max(x[i] for x in xs) for i in (3, 4)]
        line = report[key]
        for ratio, index in zip(ratios, (7, 11, 12), strict=True):
            assert abs(float(line[index]) - 100*(ratio-1)) <= .00500001, (key, line, ratios)
        for t, index in zip(times, (5, 6), strict=True):
            assert abs(float(line[index])-t) <= .00000051
        assert list(map(int, line[-2:])) == peaks
        print(*key, *(f"{v:.7f}" for v in ratios + times), *peaks)
        if a == b and not .95 <= ratios[0] <= 1.05:
            controls.append((key, ratios[0]))
        if n == 1000000 and layout == "original" and case == "sensor" and (a, b) == ("owner", "counter"):
            main.extend(ratios)
    print("exceptions", len(controls))
    for key, ratio in controls:
        print("control", *key, f"{ratio:.7f}")
    relevant = [k for k, _ in controls if k[0] == "sensor" and k[2] == "1000000-original"]
    assert len(main) == 6
    print("sensor original", "inconclusive" if relevant else "pass" if max(main) < .95 else "fail")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("root", type=Path)
    review(opt.parse_args().root)
