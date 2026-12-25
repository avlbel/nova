"""Independently replay the schedule, reply digests and ratios in param-results."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
import struct

HERE = Path(__file__).resolve().parent
KEYS = ["python", "old-gcc", "old-clang", "new-gcc", "new-clang"]
BOUNDARIES = (0, 12, 18, 20, 36, 42, 50, 52)
GROUPS = ("base", "six", "outside", "generated", "fields", "parameters", "modules")


def responses(meta):
    assert list(meta["builds"]) == KEYS
    assert sha256((HERE / "driver_meter.c").read_bytes()).hexdigest() == meta["meter"]
    assert len({doc["sha256"] for doc in meta["docs"].values()}) == 52
    expected = {}
    for name, doc in meta["docs"].items():
        replies = doc["answers"]
        assert list(replies) == KEYS
        assert all(replies[k] == replies["old-gcc"] for k in KEYS[1:])
        if name in ("outside-if", "outside-while"):
            assert replies["new-clang"][0] == "E_B4" and replies["python"][0] != "E_B4"
        else:
            assert replies["python"] == replies["new-gcc"]
        for key, (code, status, out, err) in replies.items():
            assert not out and bool(err) == bool(status) and status == int(code != "ok")
            if status:
                assert json.loads(err)["code"] == code
            digest = sha256()
            for data in (code.encode(), bytes([status]), out.encode(), err.encode()):
                digest.update(struct.pack("<Q", len(data)) + data)
            expected[name, key] = digest.hexdigest()[:16]
    return expected


def replay(folder, rounds):
    meta = json.loads((folder / "host.json").read_text())
    assert meta["rounds"] == rounds and meta["seed"] == 2781 and meta["cpu"] == [0]
    names = list(meta["docs"])
    assert len(names) == 52 and names[18:20] == ["outside-if", "outside-while"]
    hashes = responses(meta)
    first, second = [], []
    rng = Random(2781)
    for turn in range(rounds):
        order = names.copy()
        rng.shuffle(order)
        for name in order:
            variants = KEYS.copy()
            rng.shuffle(variants)
            first.extend(("ab", turn, name, key) for key in variants)
            second.extend(("ba", turn, name, key) for key in variants[::-1])
    points = {}
    with (folder / "run.csv").open() as stream:
        for event, row in zip(first + second, csv.DictReader(stream), strict=True):
            actual = row["order"], int(row["round"]), row["name"], row["key"]
            assert event == actual and event not in points and row["answer"] == hashes[event[2:]]
            points[event] = int(row["ns"]), int(row["kib"])
            assert min(points[event]) > 0
    assert len(points) == 520 * rounds
    print("counts", len(points), len(names), rounds)
    misses = []
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            new = "new-" + cc
            for i, metric in enumerate(("time", "rss")):
                for group, lo, hi in zip(GROUPS, BOUNDARIES[:-1], BOUNDARIES[1:], strict=True):
                    def ratio(name, key):
                        return median(points[order, j, name, new][i] / points[order, j, name, key][i]
                                      for j in range(rounds))

                    docs = names[lo:hi]
                    values = {name: ratio(name, "old-" + cc) for name in docs}
                    for name, value in values.items():
                        if value > 1.10:
                            misses.append((order, new, metric, name, value))
                    middle = median(values.values())
                    if middle > 1.05:
                        misses.append((order, new, metric, group, middle))
                    control = "-" if group == "outside" else "%.5f" % median(
                        ratio(name, "python") for name in docs)
                    print(order, new, metric, group, "%.5f" % middle,
                          "%.5f" % min(values.values()), "%.5f" % max(values.values()), control)
    print("exceeded", len(misses))
    for row in misses:
        print(*row)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    replay(args.folder, 1 if args.pilot else 64)
