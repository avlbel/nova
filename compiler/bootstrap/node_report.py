"""Validate and summarize the Node study, without building or running a compiler."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path
from statistics import median

import node_study as lab

tree = lab.tree
BASE, KEYS, LARGE = lab.BASE, lab.KEYS, lab.LARGE


def read(save, rounds):
    texts, original = lab.sources()
    meta = json.loads((save / "host.json").read_text())
    assert meta["docs"] == original and meta["cpu"] == [0]
    assert (meta["seed"], meta["start_seed"]) == (tree.ht.SEED, lab.SEED)
    assert (meta["rounds"], meta["start_rounds"]) == (rounds, rounds * 2)
    assert set(meta["builds"]) == set(BASE) == set(meta["files"])
    base = meta["files"]["python"]
    assert meta["files"]["gcc"] == meta["files"]["clang"]
    assert len(base) == len(meta["files"]["gcc"]) == 120
    with (lab.HERE / "diagnostic-results/refs-corpus.csv").open() as f:
        paths = [r["path"] for r in csv.DictReader(f)]
    outside = {
        "compiler/examples/v01/entity.nova", "compiler/generalization/cache.nova",
        "compiler/generalization/tree.nova", "compiler/generalization/world.nova",
        "compiler/queue/entity/access/bind1.nova", "compiler/queue/entity/access/bind2.nova",
    }
    for key in BASE:
        b = meta["builds"][key]
        assert b["build_ns"] > 0 and b["slotted"] != b["files"]["syntax01.py"]
        assert all(len(bytes.fromhex(t)) == 32 for t in [b["slotted"], *b["files"].values()])
        for path, row, ref in zip(paths, meta["files"][key], base, strict=True):
            assert len(bytes.fromhex(row[0])) == len(bytes.fromhex(row[2])) == 32
            if key != "python" and path in outside:
                # The earlier parser itself rejects conditional binding.
                assert row[1] == "E_B4" and ref[1] == "ok"
            else:
                assert row == ref
    for name in LARGE:
        cases = meta["allocations"][name]
        assert set(cases) == set(KEYS)
        assert all(len(case) == 3 for case in cases.values())
        assert len({n for case in cases.values() for n, _, _ in case}) == 1
        assert all(0 < n < live <= peak for case in cases.values() for n, live, peak in case)
    start, times = {}, {}
    with (save / "start.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == lab.HEADER
        for request, row in zip(lab.schedule(2 * rounds), rows, strict=True):
            assert row[:-1] == list(map(str, request)) and request not in start
            start[request] = int(row[-1])
            assert start[request] > 0
    with (save / "run.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == tree.FIELDS
        schedule = tree.ht.schedule(texts, rounds, KEYS)
        for event, row in zip(schedule, rows, strict=True):
            assert row[:5] == list(map(str, event)) and event not in times
            stage, _, _, name, key = event
            reps, ns, peak, sha, raw, transfer = row[5:]
            assert sha == original[name][stage]
            assert int(reps) == tree.reps(stage, len(texts[name]))
            assert int(ns) > 0 and int(peak) > 0
            active = stage == "hot" and not key.startswith("python-")
            for number in (raw, transfer):
                assert int(number) > 0 if active else int(number) == 0
            times[event] = (int(ns), int(peak), int(transfer))
    return meta, start, times


def ratio(a, b):
    return median(x / y for x, y in zip(a, b, strict=True))


def show(save, rounds):
    meta, start, times = read(save, rounds)
    print("counts", len(times), len(start))
    compact = True
    for name in LARGE:
        for key in BASE:
            values = meta["allocations"][name]
            a, b = [values[key + "-" + suffix] for suffix in lab.LAYOUTS]
            n = a[0][0]
            before, after, high, low = [median(row[i] for row in rows)
                                        for i in (1, 2) for rows in (a, b)]
            saving = (before - after) / n
            print("live", name, key, n, before, after, high, low, round(saving, 4))
            compact &= saving >= 24
    dominated = True
    safe, gain, outliers = [], [], []
    for order in ("ab", "ba"):
        for key in KEYS:
            rows = [[start[order, turn, key, cmd] for turn in range(rounds * 2)]
                    for cmd in lab.START]
            ratios = [ratio(row, rows[2]) for row in rows[:2]]
            print("start", order, key, *(round(median(r) / 1e6, 5) for r in rows),
                  *(round(x, 5) for x in ratios))
            if key.endswith("-dict"):
                dominated &= ratios[1] >= 0.70
        for key in BASE:
            cases = []
            for name in meta["docs"]:
                values = []
                for stage, index in (("hot", 0), ("hot", 1), ("cli", 0), ("cli", 1), ("hot", 2)):
                    if key == "python" and index == 2:
                        continue
                    a, b = [[times[stage, order, t, name, key + "-" + layout][index]
                             for t in range(rounds)] for layout in lab.LAYOUTS]
                    values.append(ratio(b, a))
                cases.append(values)
                print("case", order, key, name, *(round(v, 5) for v in values))
                if key != "python" and name in LARGE:
                    if max(values) > 1.10:
                        safe.append((order, key, name))
                    if min(values[:2]) > 0.95:
                        gain.append((order, key, name))
                if max(values) > 1.10:
                    outliers.append((order, key, name))
            print("all", order, key, *(round(median(v), 5) for v in zip(*cases, strict=True)))
    print("outliers", outliers)
    print("compact", compact, "startup", dominated, "guard misses", safe, "gain misses", gain)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("save", type=Path)
    opt.add_argument("--small", action="store_true")
    args = opt.parse_args()
    show(args.save, 1 if args.small else tree.ROUNDS)
