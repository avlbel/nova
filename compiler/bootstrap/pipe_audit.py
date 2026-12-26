"""Independent replay of the bounded pipe study. Never launch the compiler."""

from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
import csv
from hashlib import sha256
import json
from pathlib import Path
import random
from statistics import median

import let_sequence

HERE = Path(__file__).resolve().parent
SIZES = [1, 2, 4, 8, 16, 32]
KEYS = ["python", "gcc", "clang"]
MODES = ["fresh", "pipe", "fresh2", "pipe2"]
TRACES = {
    "short": [0, 3, 2, 5, 7, 8, 10, 0, 11, 4, 1, 2, 6, 14, 15, 16] * 2,
    "mixed": [0, 17, 3, 18, 2, 19, 13, 0, 8, 20, 9, 21, 5, 17, 12, 0] * 2,
    "large": [19, 20, 21, 17, 19, 18, 21, 20] * 4,
}


def word(n):
    return n.to_bytes(4, "little")


def digests(meta):
    old = json.loads((HERE / "let-results/host.json").read_text())
    assert meta["builds"] == old["builds"] and meta["traces"] == TRACES
    for script in ("pipe_client.c", "pipe_child.py"):
        assert meta["scripts"][script] == sha256((HERE / script).read_bytes()).hexdigest()
    assert meta["seed"] == 29548 and meta["cpu"] == [0] and meta["machine"] == "x86_64"
    # Reconstruct the five larger texts from the fixed source corpus, not the measurement packets.
    import indexed_time
    corpus = indexed_time.element_inputs()
    names = ["outside-if", "borrow512", "writeIndex16", "indexedModule", "readLet512", "letModule"]
    docs = let_sequence.cases()
    for name in names[1:]:
        docs.append((corpus[name].decode(), ["--check"], "ok"))
    assert docs[13][0].encode() == corpus[names[0]]
    assert len(docs) == len(meta["sources"]) == 22
    result = {}
    for key in KEYS:
        records = []
        for i, ((text, flags, expected), rec) in enumerate(zip(docs, meta["sources"], strict=True)):
            assert list(flags) == rec["args"] and rec["size"] == len(text.encode())
            assert rec["sha256"] == sha256(text.encode()).hexdigest()
            answer = meta["answers"][key][i]
            status, out, err = answer
            if i == 13 or i >= 17:
                which = "python" if key == "python" else "new-" + key
                baseline = old["docs"][names[0 if i == 13 else i - 16]]
                assert baseline["sha256"] == rec["sha256"] and answer == baseline["answers"][which][1:]
            if expected is not None:
                assert answer == meta["answers"]["python"][i]
                assert (json.loads(err)["code"] if err else "ok") == expected
            assert status == int(bool(err))
            records.append([text, " ".join(flags) + "\n", status, out, err])
        for trace, indices in TRACES.items():
            for size in SIZES:
                checksum = sha256(word(size))
                for i in indices[:size]:
                    for value in records[i]:
                        if isinstance(value, int):
                            checksum.update(word(value))
                        else:
                            data = value.encode()
                            checksum.update(word(len(data)))
                            checksum.update(data)
                result[key, trace, size] = checksum.hexdigest()
    return result


def events(rounds, sizes=SIZES, seed=29548):
    rng = random.Random(seed)
    names = list(TRACES)
    groups = len(names) * len(sizes)
    for start in range(0, rounds, 12):
        queues = [deque(rng.sample(range(12), 12)) for _ in range(groups)]
        for turn in range(start, min(start + 12, rounds)):
            group_order = rng.sample(range(groups), groups)
            for order in ["ab", "ba"]:
                for group in group_order:
                    a, b = divmod(group, len(sizes))
                    for pos, index in enumerate(queues[group] if order == "ab" else reversed(queues[group])):
                        key, mode = divmod(index, 4)
                        yield pos, (order, turn, names[a], sizes[b], KEYS[key], MODES[mode])
            for q in queues:
                q.rotate(-1)


def audit(folder, rounds):
    meta = json.loads((folder / "host.json").read_text())
    assert meta["rounds"] == rounds
    hashes = digests(meta)
    audit_rows(folder, rounds, SIZES, 29548,
               {(k, t, n, m): h for (k, t, n), h in hashes.items() for m in MODES})


def audit_rows(folder, rounds, sizes, seed, hashes):
    slots = Counter()
    table = defaultdict(dict)
    calls = maximum = count = 0
    minimum = float("inf")
    with (folder / "run.csv").open() as stream:
        r = csv.DictReader(stream)
        assert r.fieldnames == "order round trace size key mode ns first_ns peak_kib client_kib packet".split()
        for (pos, exp), row in zip(events(rounds, sizes, seed), r, strict=True):
            order, turn, trace, size, key, mode = exp
            assert list(row.values())[:6] == [str(x) for x in exp] and len(row) == 11
            assert row["packet"] == hashes[key, trace, size, mode]
            t, first, peak, client = [int(row[k]) for k in ("ns", "first_ns", "peak_kib", "client_kib")]
            assert 0 < first <= t and 0 < client < peak
            minimum, maximum = min(minimum, peak), max(maximum, client)
            count += 1
            calls += size
            slots[order, trace, size, key, mode, pos] += 1
            table[order, key, trace, size][turn, mode] = (t, first, peak)
    series = 72 * len(sizes)
    assert count == series * rounds and calls == 72 * sum(sizes) * rounds
    if rounds > 1:
        assert len(slots) == series * 12 and set(slots.values()) == {rounds // 12}
    print("counts", count, calls)
    print("client_max child_min", maximum, minimum)
    print("order key trace size fresh_ms pipe_ms fresh_first_ms pipe_first_ms fresh_kib pipe_kib",
          "time time2 time_freshAA time_pipeAA rss rss2 rss_freshAA rss_pipeAA pass")
    for order in ["ab", "ba"]:
        for key in KEYS:
            for trace in TRACES:
                for size in sizes:
                    part = table[order, key, trace, size]
                    absolute, relative, valid = [], [], True
                    for i in range(3):
                        cols = {m: [part[j, m][i] for j in range(rounds)] for m in MODES}
                        for m in ("fresh", "pipe"):
                            absolute.append(median(cols[m]) / (1 if i == 2 else 1000000))
                        if i != 1:
                            for num, den in [("pipe", "fresh"), ("pipe2", "fresh2"),
                                             ("fresh2", "fresh"), ("pipe2", "pipe")]:
                                v = median(a / b for a, b in zip(cols[num], cols[den], strict=True))
                                relative.append(v)
                                if den.startswith("fresh") and num.startswith("pipe"):
                                    valid &= v <= (1.25 if i == 2 else 0.85)
                                else:
                                    valid &= 0.9 <= v <= 1.1
                    print(order, key, trace, size, *(format(x, ".6f") for x in absolute + relative), int(valid))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    audit(args.folder, 1 if args.pilot else 48)
