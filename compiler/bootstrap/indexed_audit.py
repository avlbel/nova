"""Cross-check balanced rotations, replies, medians and gates from CSV and JSON."""

from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
import csv
from hashlib import sha256
import json
from pathlib import Path
import random
from statistics import median
import struct

HERE = Path(__file__).resolve().parent
KEYS = ["python", "old-gcc", "old-clang", "new-gcc", "new-clang"]
LABELS = KEYS + ["repeat-gcc", "repeat-clang"]
SIZES = dict(base=12, six=6, outside=2, generated=16, fields=6, parameters=8, modules=2,
             indexed=8, self=1)


def answers(meta, sizes, previous):
    ref = json.loads((HERE / previous / "host.json").read_text())
    assert meta["meter"] == sha256((HERE / "driver_meter.c").read_bytes()).hexdigest()
    assert list(meta["builds"]) == KEYS
    for key in KEYS[:3]:
        prior = key.replace("old-", "new-") if previous == "record-cost" else key
        assert meta["builds"][key] == ref["builds"][prior]
    if previous == "record-cost":
        for tool in ("gcc", "clang"):
            a, b = [meta["builds"][role + tool] for role in ("old-", "new-")]
            assert len(a) == 57 and a.keys() == b.keys()
            assert sorted(k for k in a if a[k] != b[k]) == [
                "_nova_parse.cpython-312-x86_64-linux-gnu.so", "parser.c"]
    docs = meta["docs"]
    assert list(docs)[:len(ref["docs"])] == list(ref["docs"])
    assert len(docs) == len({row["sha256"] for row in docs.values()}) == sum(sizes.values())
    result = {}
    for name, doc in docs.items():
        if name in ref["docs"]:
            assert doc == ref["docs"][name]
        elif any(v != ["ok", 0, "", ""] for v in doc["answers"].values()):
            raise ValueError(name)
        values = doc["answers"]
        assert list(values) == KEYS and all(values[k] == values["old-gcc"] for k in KEYS[1:])
        if name in ("outside-if", "outside-while"):
            assert values["new-gcc"][0] == "E_B4" and values["python"][0] != "E_B4"
        else:
            assert values["python"] == values["new-clang"]
        for key, (code, status, out, err) in values.items():
            assert not out and bool(err) == bool(status) and status == int(code != "ok")
            if status:
                assert json.loads(err)["code"] == code
            digest = sha256()
            for data in (code.encode(), bytes([status]), out.encode(), err.encode()):
                digest.update(struct.pack("<Q", len(data)) + data)
            result[name, key] = digest.hexdigest()[:16]
    return result


def read(folder, rounds, sizes, seed, previous):
    meta = json.loads((folder / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["seed"] == seed and meta["rounds"] == rounds
    signatures = answers(meta, sizes, previous)
    names = list(meta["docs"])
    with (folder / "run.csv").open() as stream:
        data = list(csv.DictReader(stream))
    half = rounds * len(names) * 7
    assert len(data) == 2 * half
    rng = random.Random(seed)
    slots = Counter()
    points = defaultdict(list)
    for first in range(0, rounds, 7):
        patterns = {}
        for name in names:
            keys, offsets = LABELS.copy(), list(range(7))
            rng.shuffle(keys)
            rng.shuffle(offsets)
            patterns[name] = keys, offsets
        for turn in range(first, min(first + 7, rounds)):
            docs = names.copy()
            rng.shuffle(docs)
            for i, name in enumerate(docs):
                keys, offsets = patterns[name]
                row = deque(keys)
                row.rotate(-offsets[turn - first])
                pos = (turn * len(names) + i) * 7
                for j, key in enumerate(row):
                    for order, at in (("ab", pos+j), ("ba", half+pos+6-j)):
                        record = data[at]
                        assert [record[h] for h in ("order", "round", "name", "key")] == [
                            order, str(turn), name, key]
                        slots[order, name, key, at % 7] += 1
                        original = key.replace("repeat", "old")
                        assert record["answer"] == signatures[name, original]
                        pair = int(record["ns"]), int(record["kib"])
                        assert min(pair) > 0
                        points[order, name, key].append(pair)
    if rounds != 1:
        assert len(slots) == 2 * len(names) * 49 and set(slots.values()) == {rounds // 7}
    assert len(points) == 14 * len(names) and all(len(series) == rounds for series in points.values())
    return names, points


def replay(folder, rounds, *, elements=False, results=False, profiles=False, direct=False):
    profiles = profiles or direct
    sizes = dict(SIZES)
    if elements or results or profiles:
        sizes.update(locals=8, localModule=1)
    if results or profiles:
        sizes.update(results=8, resultModule=1)
    if profiles:
        sizes.update(valueForms=8, valueModule=1, arrayForms=8, arrayModule=1,
                     methodForms=8, methodModule=1, recordForms=8, recordModule=1)
        seed, previous, count = 303116, "result-cost", 56
        if direct:
            sizes.update(directForms=8, directModule=1, coreModules=5, pathsModule=1, addedModules=16)
            seed, previous = 314146, "record-cost"
    elif results:
        seed, previous, count = 29779, "let-results", 56
    elif elements:
        seed, previous, count = 29370, "indexed-results", 35
    else:
        seed, previous, count = 29161, "param-results", 42
    assert rounds in (1, count)
    names, points = read(folder, rounds, sizes, seed, previous)
    print("counts", 14 * len(names) * rounds, len(names), rounds)
    if profiles:
        # A separate group gate on already measured points, no extra runs.
        sizes["generator"] = 1
        names.append("emit")
    # Earlier reports have unqualified names. Preserve their exact rendering.
    text_prefix, group_prefix = ("text/", "group/") if results or profiles else ("", "")
    exceeded = []
    for order in ["ab", "ba"]:
        for cc in ["gcc", "clang"]:
            for index, metric in enumerate(["time", "rss"]):
                offset = 0
                for group, n in sizes.items():
                    docs = names[offset:offset+n]
                    offset += n
                    for variant in ["new", "repeat"]:
                        control, python = [], []
                        for name in docs:
                            series = points[order, name, variant + "-" + cc]
                            old = points[order, name, "old-" + cc]
                            standard = points[order, name, "python"]
                            control.append(median(a[index]/b[index] for a, b in zip(series, old, strict=True)))
                            python.append(median(a[index]/b[index] for a, b in zip(series, standard, strict=True)))
                            if control[-1] > 1.10 and group != "generator":
                                exceeded.append((order, cc, metric, text_prefix + name, variant, control[-1]))
                        middle = median(control)
                        if middle > 1.05:
                            exceeded.append((order, cc, metric, group_prefix + group, variant, middle))
                        summary = [middle, min(control), max(control)]
                        print(order, cc, metric, group, variant, *(f"{x:.5f}" for x in summary),
                              "-" if group == "outside" else f"{median(python):.5f}")
    print("exceeded", len(exceeded))
    for failure in exceeded:
        print(*failure)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--pilot", action="store_true")
    variant = opt.add_mutually_exclusive_group()
    variant.add_argument("--elements", action="store_true")
    variant.add_argument("--results", action="store_true")
    variant.add_argument("--profiles", action="store_true")
    variant.add_argument("--direct", action="store_true")
    args = opt.parse_args()
    rounds = 56 if args.results or args.profiles or args.direct else 35 if args.elements else 42
    replay(args.folder, 1 if args.pilot else rounds, elements=args.elements, results=args.results,
           profiles=args.profiles, direct=args.direct)
