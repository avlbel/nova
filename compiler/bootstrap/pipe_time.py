"""Balanced, paired timing of complete, sequential file edits."""

from argparse import ArgumentParser
import csv
import json
import os
from pathlib import Path
import platform
from random import Random
import resource
from statistics import median
import subprocess as sp
import tempfile

import pipe_lab as lab

ROUNDS, SEED = 48, 29548
ORDERS = ("ab", "ba")
MODES = ("fresh", "pipe", "fresh2", "pipe2")
HEADER = "order round trace size key mode ns first_ns peak_kib client_kib packet".split()


def schedule(rounds, sizes=lab.SIZES, seed=SEED):
    rng = Random(seed)
    groups = [(name, size) for name in lab.TRACES for size in sizes]
    labels = [(key, mode) for key in lab.KEYS for mode in MODES]
    for turn in range(rounds):
        if turn % len(labels) == 0:
            permutations = {group: rng.sample(labels, len(labels)) for group in groups}
        groups_now = rng.sample(groups, len(groups))
        for order in ORDERS:
            for group in groups_now:
                entries = permutations[group]
                offset = turn % len(entries)
                batch = entries[offset:] + entries[:offset]
                for label in batch if order == "ab" else reversed(batch):
                    yield order, turn, *group, *label


def sources(cases):
    return [{"size": len(text.encode()), "sha256": lab.digest(text.encode()), "args": list(flags)}
            for text, flags, _ in cases]


def scripts():
    return {p.name: lab.digest(p.read_bytes()) for p in (lab.CLIENT, lab.CHILD)}


def packets(cases, answers):
    result = {}
    for key in lab.KEYS:
        rows = [lab.record(case, (status, out.encode(), err.encode()))
                for case, (status, out, err) in zip(cases, answers[key], strict=True)]
        for name, trace in lab.TRACES.items():
            for size in lab.SIZES:
                result[name, size, key] = lab.packet(rows, trace[:size])
    return result


def launch(root, folder, rounds):
    assert not folder.exists() and os.sched_getaffinity(0) == {0}
    assert os.environ["PYTHONHASHSEED"] == "0"
    env = dict(os.environ, LC_ALL="C")
    ref, cases = lab.corpus()
    lab.build(root)
    stock = None
    answers = {}
    for key in lab.KEYS:
        result = lab.install(root, key, ref, cases, stock, env)
        if key == "python":
            stock = result
        answers[key] = lab.response_rows(result)
    data = packets(cases, answers)
    revision = sp.check_output(["git", "-C", lab.HERE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(revision=revision, cpu=[0], seed=SEED, rounds=rounds, scripts=scripts(),
                python=platform.python_version(), machine=platform.machine(),
                system=platform.release(), libc=platform.libc_ver(), builds=ref["builds"],
                sources=sources(cases), traces=lab.TRACES, answers=answers)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    for (_, _, key), payload in data.items():
        for mode in MODES[:2]:
            lab.measure(root, env, key, mode, payload)
    with (folder / "run.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for event in schedule(rounds):
            order, turn, name, size, key, mode = event
            if (order, turn) != last:
                last = order, turn
                stream.flush()
                print(*last, flush=True)
            block = data[name, size, key]
            numbers = lab.measure(root, env, key, mode.removesuffix("2"), block)
            writer.writerow([*event, *numbers, lab.digest(block)])


def read(folder, rounds):
    meta = json.loads((folder / "host.json").read_text())
    ref, cases = lab.corpus()
    assert meta["traces"] == lab.TRACES and meta["sources"] == sources(cases)
    assert meta["scripts"] == scripts() and meta["builds"] == ref["builds"]
    assert meta["cpu"] == [0] and meta["seed"] == SEED and meta["rounds"] == rounds
    answers = meta["answers"]
    for key in lab.KEYS:
        for i, (_, _, code) in enumerate(cases):
            expected = code or ("E_TYPE" if key == "python" else "E_B4")
            status, out, err = answers[key][i]
            assert status == int(expected != "ok")
            assert (json.loads(err)["code"] if err else "ok") == expected
            if code:
                assert answers[key][i] == answers["python"][i]
        label = "python" if key == "python" else "new-" + key
        for i, name in zip((13, *range(17, 22)), lab.let_warm.NAMES, strict=True):
            assert answers[key][i] == ref["docs"][name]["answers"][label][1:]
    blocks = {k: lab.digest(v) for k, v in packets(cases, answers).items()}
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == HEADER
        for event, row in zip(schedule(rounds), reader, strict=True):
            order, turn, name, size, key, mode, total, first, peak, client, digest = row
            assert event == (order, int(turn), name, int(size), key, mode) and event not in points
            assert digest == blocks[name, int(size), key]
            values = tuple(map(int, (total, first, peak, client)))
            assert values[0] >= values[1] > 0 and values[2] > values[3] > 0
            points[event] = values
    return points


def report(folder, rounds):
    summarize(read(folder, rounds), rounds, lab.SIZES)


def summarize(points, rounds, sizes):
    print("counts", len(points), sum(e[3] for e in points))
    print("client_max child_min", max(r[3] for r in points.values()), min(r[2] for r in points.values()))
    print("order key trace size fresh_ms pipe_ms fresh_first_ms pipe_first_ms fresh_kib pipe_kib",
          "time time2 time_freshAA time_pipeAA rss rss2 rss_freshAA rss_pipeAA pass")
    for order in ORDERS:
        for key in lab.KEYS:
            for name in lab.TRACES:
                for size in sizes:
                    rows = [[points[order, turn, name, size, key, mode] for mode in MODES]
                            for turn in range(rounds)]
                    numbers = [median(r[m][i] for r in rows) / scale
                               for i, scale in enumerate((1e6, 1e6, 1)) for m in (0, 1)]
                    ratios = [median(r[a][i] / r[b][i] for r in rows)
                              for i in (0, 2) for a, b in ((1, 0), (3, 2), (2, 0), (3, 1))]
                    valid = (max(ratios[:2]) <= 0.85 and max(ratios[4:6]) <= 1.25
                             and all(0.90 <= ratios[i] <= 1.10 for i in (2, 3, 6, 7)))
                    print(order, key, name, size, *(f"{v:.6f}" for v in numbers + ratios), int(valid))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if args.smoke:
        with tempfile.TemporaryDirectory() as work:
            lab.smoke(Path(work))
    else:
        count = 1 if args.pilot else ROUNDS
        if args.new:
            with tempfile.TemporaryDirectory() as work:
                launch(Path(work), args.new, count)
        report(args.new or args.match, count)
