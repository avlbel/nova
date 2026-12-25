"""Follow-up on four selected inputs. Keep wall time, user CPU and system CPU."""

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

import guard_time
import indexed_host
import indexed_time as full
import member_host
import node_study
import snapshot_cli as cli
import snapshot_time as timing

BASE = Path(__file__).resolve().parent
SEED, ROUNDS = 29184, 84
NAMES = ("outside-if", "borrow512", "writeIndex16", "indexedModule")
HEADER = [*timing.HEADER, "user_us", "system_us"]


def meter():
    # Keep the original file and its hash intact for historical replays.
    old = r'''assert(f && fprintf(f, "%lld %ld\n", elapsed, usage.ru_maxrss) > 0);'''
    new = r'''long long user = 1000000LL * usage.ru_utime.tv_sec + usage.ru_utime.tv_usec;
    long long system_time = 1000000LL * usage.ru_stime.tv_sec + usage.ru_stime.tv_usec;
    assert(f && fprintf(f, "%lld %ld %lld %lld\n", elapsed, usage.ru_maxrss,
                        user, system_time) > 0);'''
    src = timing.METER.read_text()
    assert src.count(old) == 1
    return src.replace(old, new).encode()


def measure(root, key, env, data):
    folder = root / key
    (folder / "sample.nova").write_bytes(data)
    command = [root / "meter", root / "point", sys.executable, "-S", "nova01.py",
               "--library", "--check", "--diagnostics=json", "sample.nova"]
    child = sp.run(command, cwd=folder, env=env, capture_output=True, timeout=60)
    assert child.returncode in (0, 1) and not child.stdout
    code = json.loads(child.stderr)["code"] if child.returncode else "ok"
    reply = (code, child.returncode, child.stdout, child.stderr)
    return reply, tuple(map(int, (root / "point").read_text().split()))


def baseline():
    meta = json.loads((BASE / "indexed-results/host.json").read_text())
    texts = full.inputs()
    hashes = full.verify(meta, texts, full.ROUNDS)
    return meta, texts, hashes


def run(root, folder):
    assert not folder.exists()
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    ref, texts, _ = baseline()
    sp.run(["gcc", "-O2", "-std=c11", "-x", "c", "-", "-o", root / "meter"],
           input=meter(), check=True)
    envs = cli.install(root, cli.KEYS, control=member_host, candidate=indexed_host,
                       marker=b"fn_array_record(")
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    assert builds == ref["builds"]
    docs = {name: ref["docs"][name] for name in NAMES}
    for name in NAMES:
        for key in cli.KEYS:
            result, stats = measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(result) == docs[name]["answers"][key] and len(stats) == 4
    revision = sp.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(cpu=[0], builds=builds, meter=sha256(meter()).hexdigest(), revision=revision,
                docs=docs, rounds=ROUNDS, seed=SEED)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (folder / "run.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for order, turn, name, label in full.schedule(NAMES, ROUNDS, SEED):
            if last != (order, turn) and turn % 7 == 0:
                last = order, turn
                stream.flush()
                print(*last, flush=True)
            key = full.profile(label)
            reply, (ns, kib, user, system) = measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(reply) == docs[name]["answers"][key]
            writer.writerow((order, turn, name, label, ns, kib, cli.signature(reply)[:16], user, system))


def report(folder):
    ref, _, hashes = baseline()
    meta = json.loads((folder / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["builds"] == ref["builds"]
    assert meta["meter"] == sha256(meter()).hexdigest()
    assert meta["docs"] == {name: ref["docs"][name] for name in NAMES}
    assert meta["rounds"] == ROUNDS and meta["seed"] == SEED
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == HEADER
        for event, row in zip(full.schedule(NAMES, ROUNDS, SEED), reader, strict=True):
            arm, j, name, label, ns, kib, sig, user, system = row
            assert event == (arm, int(j), name, label) and event not in points
            assert sig == hashes[name][full.profile(label)]
            cpu = int(user) + int(system)
            assert min(int(user), int(system)) >= 0 and min(int(ns), int(kib), cpu) > 0
            points[event] = int(ns), cpu, int(kib)
    assert len(points) == 4704
    print("counts", len(points), ROUNDS)
    print("order cc name metric new/old repeat/old max/min")
    misses, wins = [], 0
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            for name in NAMES:
                spread = []
                for i, metric in enumerate(("wall", "cpu", "rss")):
                    def series(key):
                        return [points[order, j, name, key + "-" + cc][i] for j in range(ROUNDS)]
                    old = series("old")
                    ratios = []
                    for key in ("new", "repeat"):
                        ratio = median(x/y for x, y in zip(series(key), old, strict=True))
                        ratios.append(ratio)
                        if ratio > 1.10:
                            misses.append((order, cc, metric, name, key, ratio))
                        if name == "indexedModule" and ratio > 1.05:
                            misses.append((order, cc, metric, "self", key, ratio))
                    gap = median(max(x,y)/min(x,y) for x, y in zip(series("repeat"), old, strict=True))
                    spread.append(gap)
                    print(order, cc, name, metric, *(f"{v:.5f}" for v in [*ratios, gap]))
                wins += int(spread[0] > spread[1])
    print("wall_larger", wins, 16)
    print("exceeded", len(misses))
    for failure in misses:
        print(*failure)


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
