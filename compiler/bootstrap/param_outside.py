"""Separate full-process check of B4 refusals with a repeated control in every block."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import tempfile

import guard_time
import node_study
import param_cli
import snapshot_cli as cli
import snapshot_time as timing

BASE = Path(__file__).resolve().parent
SEED = 28901
ROUNDS = 256
LABELS = (*cli.KEYS, "repeat-gcc", "repeat-clang")


def profile(label):
    return label.replace("repeat-", "old-")


def inputs():
    old = guard_time.inputs()
    first, second = old["outside-if"], old["outside-while"]
    return {"outside-if": first, "outside-while": second,
            "inside-if": first.replace(b" || ", b" && "),
            "inside-while": second.replace(b" && !let ", b" && let ")}


def schedule(names):
    for order in ("ab", "ba"):
        rng = Random(SEED)
        for turn in range(ROUNDS):
            texts = list(names)
            rng.shuffle(texts)
            for name in texts:
                labels = list(LABELS)
                rng.shuffle(labels)
                for label in labels if order == "ab" else reversed(labels):
                    yield order, turn, name, label


def verify(meta):
    reference = json.loads((BASE / "param-results/host.json").read_text())
    assert meta["builds"] == reference["builds"]
    assert meta["meter"] == reference["meter"] == sha256(timing.METER.read_bytes()).hexdigest()
    assert meta["seed"] == SEED and meta["rounds"] == ROUNDS and meta["cpu"] == [0]
    assert list(meta["docs"]) == list(inputs())
    digests = {}
    for name, text in inputs().items():
        doc = meta["docs"][name]
        assert doc["sha256"] == sha256(text).hexdigest() and doc["size"] == len(text)
        if name.startswith("outside"):
            assert doc == reference["docs"][name]
        else:
            assert all(row == ["ok", 0, "", ""] for row in doc["answers"].values())
        digests[name] = timing.verify(doc["answers"], name)
    return digests


def run(root, folder):
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    assert not folder.exists()
    sp.run(["gcc", "-O2", "-std=c11", timing.METER, "-o", root / "meter"], check=True)
    envs = param_cli.install(root, cli.KEYS)
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    texts, docs = inputs(), {}
    for name, text in texts.items():
        answers = {}
        for key in cli.KEYS:
            result = timing.measure(root, key, envs[key], text)[0]
            answers[key] = guard_time.unpack(result)
        docs[name] = dict(size=len(text), sha256=sha256(text).hexdigest(), answers=answers)
    revision = sp.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(cpu=[0], builds=builds, meter=sha256(timing.METER.read_bytes()).hexdigest(),
                revision=revision, docs=docs, rounds=ROUNDS, seed=SEED)
    verify(meta)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (folder / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(timing.HEADER)
        last = None
        for order, turn, name, label in schedule(texts):
            if last != (order, turn) and turn % 16 == 0:
                last = order, turn
                out.flush()
                print(*last, flush=True)
            key = profile(label)
            reply, ns, kib = timing.measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(reply) == docs[name]["answers"][key]
            writer.writerow((order, turn, name, label, ns, kib, cli.signature(reply)[:16]))


def report(folder):
    meta = json.loads((folder / "host.json").read_text())
    hashes = verify(meta)
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == timing.HEADER
        for event, row in zip(schedule(hashes), reader, strict=True):
            order, turn, name, label, ns, kib, digest = row
            assert event == (order, int(turn), name, label) and event not in points
            assert hashes[name][profile(label)] == digest
            points[event] = int(ns), int(kib)
            assert min(points[event]) > 0
    assert len(points) == 14336
    print("counts", len(points), ROUNDS)
    misses = []
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            for i, metric in enumerate(("time", "rss")):
                for group in ("outside", "inside"):
                    for variant in ("new", "repeat"):
                        ratios = []
                        for kind in ("if", "while"):
                            name = group + "-" + kind
                            ratio = median(
                                points[order, j, name, variant + "-" + cc][i] /
                                points[order, j, name, "old-" + cc][i] for j in range(ROUNDS))
                            ratios.append(ratio)
                            if ratio > 1.10:
                                misses.append((order, cc, metric, name, variant, ratio))
                        value = median(ratios)
                        if value > 1.05:
                            misses.append((order, cc, metric, group, variant, value))
                        print(order, cc, metric, group, variant,
                              *(f"{v:.5f}" for v in [*ratios, value]))
    print("exceeded", len(misses))
    for row in misses:
        print(*row)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    args = opt.parse_args()
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new)
    report(args.new or args.match)
