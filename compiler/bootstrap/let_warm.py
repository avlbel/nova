"""Diagnostic breakdown of one module import and five library checks per process."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

import indexed_time as full
import member_host
import node_study
import snapshot_cli as cli

HERE = Path(__file__).resolve().parent
WORKER = (HERE / "let_worker.py").read_text()
SEED, ROUNDS = 29306, 14
NAMES = ("outside-if", "borrow512", "writeIndex16", "indexedModule", "readLet512", "letModule")
HEADER = "order round name key import_ns first_ns warm1_ns warm2_ns warm3_ns warm4_ns answer".split()


def baseline():
    study = full.elements()
    meta = json.loads((HERE / "let-results/host.json").read_text())
    texts = study.corpus()
    hashes = full.verify(meta, texts, study.rounds, study)
    return meta, texts, hashes


def measure(root, key, env, body, expected):
    folder = root / key
    (folder / "sample.nova").write_bytes(body)
    command = [sys.executable, "-S", "-c", WORKER, "--library", "--check",
               "--diagnostics=json", "sample.nova"]
    child = sp.run(command, cwd=folder, env=env, capture_output=True, timeout=60)
    assert not child.returncode and not child.stderr, child.stderr[-600:]
    loaded, calls = json.loads(child.stdout)
    assert loaded > 0 and len(calls) == 5
    times = [loaded]
    for elapsed, status, out, err in calls:
        code = json.loads(err)["code"] if status else "ok"
        assert elapsed > 0 and [code, status, out, err] == expected, (key, status, err[:250])
        times.append(elapsed)
    return times


def run(root, folder):
    assert not folder.exists()
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    ref, texts, hashes = baseline()
    study = full.elements()
    envs = cli.install(root, cli.KEYS, control=member_host, candidate=study.candidate,
                       marker=study.marker)
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    assert builds == ref["builds"]
    docs = {name: ref["docs"][name] for name in NAMES}
    for name in NAMES:
        for key in cli.KEYS:
            measure(root, key, envs[key], texts[name], docs[name]["answers"][key])
    revision = sp.check_output(["git", "-C", HERE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(cpu=[0], builds=builds, worker=sha256(WORKER.encode()).hexdigest(),
                revision=revision, docs=docs, rounds=ROUNDS, seed=SEED)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (folder / "run.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for order, turn, name, label in full.schedule(NAMES, ROUNDS, SEED):
            if last != (order, turn):
                last = order, turn
                stream.flush()
                print(*last, flush=True)
            key = full.profile(label)
            times = measure(root, key, envs[key], texts[name], docs[name]["answers"][key])
            writer.writerow((order, turn, name, label, *times, hashes[name][key]))


def read(folder):
    ref, _, hashes = baseline()
    meta = json.loads((folder / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["builds"] == ref["builds"]
    assert meta["worker"] == sha256(WORKER.encode()).hexdigest()
    assert meta["docs"] == {name: ref["docs"][name] for name in NAMES}
    assert meta["rounds"] == ROUNDS and meta["seed"] == SEED
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == HEADER
        for event, row in zip(full.schedule(NAMES, ROUNDS, SEED), reader, strict=True):
            order, turn, name, label, *times, sig = row
            assert event == (order, int(turn), name, label) and event not in points
            assert sig == hashes[name][full.profile(label)]
            assert len(times) == 6 and min(map(int, times)) > 0
            load, first, *warm = map(int, times)
            points[event] = load, first, sum(warm)/4, load + first
    assert len(points) == 1176
    return points


def report(folder):
    points = read(folder)
    print("counts", len(points), len(points)*5)
    print("order cc name import_ms first_ms warm_ms import_share warm/initial warm/first",
          "A/A_import A/A_first A/A_warm A/A_initial")
    wins = dict.fromkeys(NAMES, 0)
    smaller = 0
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            for name in NAMES:
                def rows(key):
                    return [points[order, j, name, key + "-" + cc] for j in range(ROUNDS)]
                new = rows("new")
                times = [median(r[i] for r in new)/1e6 for i in range(3)]
                ratios = [median(r[i]/r[j] for r in new) for i, j in ((0,3), (2,3), (2,1))]
                controls = list(zip(rows("old"), rows("repeat"), strict=True))
                spread = [median(max(a[i], b[i])/min(a[i], b[i]) for a, b in controls)
                          for i in range(4)]
                wins[name] += int(ratios[1] < 0.80)
                smaller += int(spread[2] < spread[3])
                print(order, cc, name, *(f"{v:.5f}" for v in [*times, *ratios, *spread]))
    print("below_0.80_all", sum(n == 4 for n in wins.values()), len(NAMES))
    print("warm_dispersion_smaller", smaller, 24)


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
