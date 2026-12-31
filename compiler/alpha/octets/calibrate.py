"""Audit every A12.2 quartet. Compute all four estimators on identical samples."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median
import sys

from quartets import (DIRECT, HEADER, HERE, KINDS, ROUNDS, SEEDS, digest, expected, schedule)


CLOCKS = ("wall", "cpu")
METHODS = tuple(k+"_"+m for k in CLOCKS for m in ("pair", "quad"))


def estimate(group, j):
    pairs = {"AB": [], "BA": []}
    quads = []
    for order, readings in group:
        values = [r[j] for r in readings]
        for offset in (0, 2):
            direction = order[offset:offset+2]
            x, y = values[offset:offset+2]
            pairs[direction].append(y/x if direction == "AB" else x/y)
        a, b = [sum(x for x, role in zip(values, order, strict=True) if role == side)
                for side in "AB"]
        quads.append(b/a)
    assert len(pairs["AB"]) == len(pairs["BA"]) == len(quads) == len(group)
    return dict(pair=median(pairs["AB"]+pairs["BA"]), quad=median(quads),
                AB=median(pairs["AB"]), BA=median(pairs["BA"]))


def decode(reader, plan):
    assert tuple(next(reader)) == HEADER
    groups = defaultdict(list)
    for expected_row, line in zip(plan, reader, strict=True):
        turn, task, kind, a, b, order, *vals = line
        assert (int(turn), task, kind, a, b, order) == expected_row
        assert len(vals) == 12
        vals = list(map(int, vals))
        assert min(vals) > 0
        readings = [tuple(vals[i:i+3]) for i in range(0, 12, 3)]
        groups[task, kind, a, b].append((order, readings))
    return groups


def read(directory):
    machine = json.loads((directory / "machine.json").read_text())
    assert machine["machine"] == "x86_64" and machine["affinity"] == [0]
    assert machine["rounds"] == ROUNDS and machine["seeds"] == list(SEEDS)
    assert machine["source"] == digest((HERE / "cpu.c").read_bytes())
    lo, hi = machine["sensor"]
    assert len(lo) == len(hi) == 3 and min(lo+hi) > 0 and 13*1024 <= hi[2]-lo[2] <= 17*1024
    ids = expected()
    results = []
    for i, seed in enumerate(SEEDS, 1):
        folder = directory / str(i)
        rows = json.loads((folder / "builds.json").read_text())
        old = json.loads((HERE / "results" / str(i) / "builds.json").read_text())
        sizes = {(x["task"], x["variant"]): (x["size"], x["text"]) for x in old}
        assert len(rows) == len(ids)
        assert {(r["task"], r["variant"]): r["sha256"] for r in rows} == ids
        for r in rows:
            assert r["time_ns"] > 0 and 0 < r["text"] < r["size"]
            assert (r["size"], r["text"]) == sizes[r["task"], r["variant"]]
        warm = json.loads((folder / "warm.json").read_text())
        peak = {(r["task"], r["variant"], r["kind"]): r["rss"] for r in warm}
        assert len(warm) == len(peak) == len(ids) * len(KINDS)
        assert set(peak) == {(t, tag, k) for t, tag in ids for k in KINDS}
        assert all(min(x["ns"], x["cpu"], x["rss"]) > 0 for x in warm)
        for control, name in DIRECT.items():
            with (folder / name).open() as f:
                groups = decode(csv.reader(f), schedule(ids, control, seed))
            assert len(groups) == (92 if control else 36)
            for (task, kind, a, b), group in sorted(groups.items()):
                assert (a == b) == control and len(group) == ROUNDS
                assert Counter(o for o, _ in group) == {"ABBA": ROUNDS//2, "BAAB": ROUNDS//2}
                r = dict(series=i, control=control, task=task, kind=kind, base=a, variant=b)
                for j, clock in enumerate(CLOCKS):
                    r.update({clock+"_"+k: v for k, v in estimate(group, j).items()})
                for side, tag in (("A", a), ("B", b)):
                    values = [v[2] for o, readings in group for s, v in zip(o, readings, strict=True)
                              if s == side]
                    assert len(values) == 2*ROUNDS
                    r[side+"_kib"] = max(peak[task, tag, kind], *values)
                results.append(r)
    return results


def error(rows, key):
    distance = [abs(r[key]-1) for r in rows]
    return (sum(not .95 <= r[key] <= 1.05 for r in rows), median(distance), max(distance))


def show(rows):
    controls = [r for r in rows if r["control"]]
    direct = [r for r in rows if not r["control"]]
    assert len(controls) == 184 and len(direct) == 72
    peak = max(max(r["A_kib"], r["B_kib"]) for r in rows)
    print("quartets", len(rows)*ROUNDS, "processes", len(rows)*ROUNDS*4,
          "peak_kib", peak, "memory_ok", peak <= 32768)
    print("method subset n failed median_abs_pct max_abs_pct")
    n0, e0, _ = error(controls, "wall_pair")
    for key in METHODS:
        for i in ("all", 1, 2, *KINDS):
            group = [r for r in controls if i in ("all", r["series"], r["kind"])]
            n, mid, worst = error(group, key)
            print(key, i, len(group), n, f"{100*mid:.4f}", f"{100*worst:.4f}")
        n, mid, _ = error(controls, key)
        print(key, "improved", n < n0 and mid < e0, "controls_ok", n == 0,
              "failed", ",".join(f'{r["series"]}/{r["task"]}/{r["kind"]}/{r["variant"]}'
                                 for r in controls if not .95 <= r[key] <= 1.05) or "-")
    for clock in CLOCKS:
        ab, ba = (median(r[clock+"_"+name] for r in controls) for name in ("AB", "BA"))
        print(clock, "control medians B/A for AB BA", round(ab, 6), round(ba, 6))
    print("method kind gain5 slower worst task module series")
    for key in METHODS:
        for kind in KINDS:
            group = [r for r in direct if r["kind"] == kind]
            per = defaultdict(list)
            for r in group:
                per[r["task"], r["variant"]].append(r[key])
            assert len(per) == 18 and all(len(g) == len(SEEDS) for g in per.values())
            worst = max(group, key=lambda x: x[key])
            print(key, kind, sum(max(g) <= .95 for g in per.values()),
                  sum(max(g) > 1 for g in per.values()), round(worst[key], 6),
                  worst["task"], worst["variant"], worst["series"])
    print("4d045fcc3ce6", *METHODS)
    for r in direct:
        if r["variant"] == "4d045fcc3ce6-bytes":
            print(r["series"], r["kind"], *(round(r[k], 6) for k in METHODS))


def emit(rows):
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: f"{v:.9f}" if isinstance(v, float) else v for k, v in r.items()})


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--csv"]):
        raise SystemExit("python3 -BS calibrate.py DIRECTORY [--csv]")
    (emit if len(sys.argv) > 2 else show)(read(Path(sys.argv[1])))
