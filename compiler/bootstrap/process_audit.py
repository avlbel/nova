"""Reconstruct B4 paired measurements independently of process_phases."""

from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
import csv
from hashlib import sha256
import json
from pathlib import Path
import random
import re
from statistics import median

import indexed_audit as audit

HERE = Path(__file__).resolve().parent
DOCS = ["self", "bad4096", "tree", "indexedModule", "nestedLet16", "readResult16"]
KEYS = audit.KEYS[1:]
PHASES = "before import first second third fourth fifth".split()
METER = "6632f6148fc1b61eb9fc64aec62172c1f0a52d62508f4c8e6d4de6d503c8ee0d"


def schedule(rounds):
    rng = random.Random(29864)
    labels = [(k, mode, copy) for k in KEYS for mode in ("fresh", "worker") for copy in (1, 2)]
    for start in range(0, rounds, 16):
        rotations = {}
        for name in DOCS:
            row, positions = labels.copy(), list(range(16))
            rng.shuffle(row)
            rng.shuffle(positions)
            rotations[name] = row, iter(positions)
        for turn in range(start, min(start + 16, rounds)):
            names = DOCS.copy()
            rng.shuffle(names)
            for i, name in enumerate(names):
                row, positions = rotations[name]
                shifted = deque(row)
                shifted.rotate(-next(positions))
                base = 192 * turn + 16 * i
                for j, label in enumerate(shifted):
                    yield base + j, ("ab", turn, name, *label)
                    yield base + 111 - j, ("ba", turn, name, *label)


def read(folder, rounds):
    full = json.loads((HERE / "result-cost/host.json").read_text())
    meta = json.loads((folder / "host.json").read_text())
    assert re.fullmatch("[0-9a-f]{40}", meta.pop("revision"))
    assert meta == dict(cpu=[0], rounds=rounds, seed=29864, meter=METER,
                        worker=sha256((HERE / "process_worker.py").read_bytes()).hexdigest(),
                        docs={n: full["docs"][n] for n in DOCS},
                        **{k: full[k] for k in ("python", "versions", "builds")})
    sizes = dict(audit.SIZES, locals=8, localModule=1, results=8, resultModule=1)
    signatures = audit.answers(full, sizes, "let-results")
    with (folder / "run.csv").open() as stream:
        rows = csv.DictReader(stream)
        assert rows.fieldnames == ("order round name key mode copy answer ns user_us system_us kib".split()
                                  + [p + s for p in PHASES for s in ("_ns", "_cpu_ns")])
        data = list(rows)
    assert len(data) == 192 * rounds
    slots, pairs = Counter(), defaultdict(dict)
    for pos, event in schedule(rounds):
        order, turn, name, key, mode, copy = event
        row = data[pos]
        assert None not in row
        assert [row[f] for f in ("order", "round", "name", "key", "mode", "copy")] == list(map(str, event))
        assert row["answer"] == signatures[name, key]
        slots[order, name, key, mode, copy, pos % 16] += 1
        assert min(int(row[f]) for f in ("user_us", "system_us")) >= 0
        target = pairs[order, key, name, turn, copy]
        target["rss", mode] = int(row["kib"])
        for unit, suffix in (("wall", "_ns"), ("cpu", "_cpu_ns")):
            total = int(row["ns"]) if unit == "wall" else 1000 * (int(row["user_us"]) + int(row["system_us"]))
            target[unit, mode] = total
            times = {p: int(row[p + suffix]) for p in PHASES}
            if mode == "fresh":
                assert not any(times.values())
                continue
            for phase, duration in times.items():
                target[unit, phase] = duration
            load = times["before"] + times["import"]
            start = load + times["first"]
            target[unit, "warm"] = (sum(times.values()) - start) / 4
            target[unit, "start"] = start
            target[unit, "load_fraction"] = load / start
            target[unit, "remaining"] = total - sum(times.values())
        assert min(target.values()) > 0
    assert len(pairs) == rounds * 96 and all(len(entry) == 28 for entry in pairs.values())
    if rounds == 64:
        assert len(slots) == 3072 and set(slots.values()) == {4}
    return pairs


def check(folder, rounds):
    pairs = read(folder, rounds)
    print("counts", 2 * len(pairs), 6 * len(pairs))
    print("order key name unit phase median1 median2 second/first spread")
    counts = {"old": Counter(), "new": Counter()}
    phases = ["fresh", "worker", *PHASES, "warm", "start", "load_fraction", "remaining"]
    for order in ("ab", "ba"):
        for key in KEYS:
            counter = counts[key.partition("-")[0]]
            for name in DOCS:
                for unit in ("wall", "cpu", "rss"):
                    for phase in phases[:2] if unit == "rss" else phases:
                        a, b = [[pairs[order, key, name, t, i][unit, phase] for t in range(rounds)]
                                for i in (1, 2)]
                        ratio = median(y / x for x, y in zip(a, b))
                        spread = median(x / y if x > y else y / x for x, y in zip(a, b))
                        print(order, key, name, unit, phase,
                              f"{median(a):.7f} {median(b):.7f} {ratio:.7f} {spread:.7f}")
                        if phase == "fresh":
                            baseline = spread
                        if unit == "wall" and (ratio < 0.9 or ratio > 1.1):
                            counter[phase] += 1
                        if spread < baseline:
                            counter[unit, phase] += 1
    for name, counter in counts.items():
        print("smaller", name, counter["wall", "second"], counter["wall", "warm"],
              counter["cpu", "second"], counter["cpu", "warm"])
        print("outside", name, counter["fresh"], counter["second"], counter["warm"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    check(args.folder, 1 if args.pilot else 64)
