"""Follow-up on selected inputs. Keep wall time, user CPU and system CPU."""

from argparse import ArgumentParser
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

import guard_time
import indexed_time as full
import member_host
import node_study
import snapshot_cli as cli
import snapshot_time as timing

BASE = Path(__file__).resolve().parent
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


@dataclass(frozen=True)
class Followup:
    source: str
    study: full.Study
    names: tuple[str, ...]
    rounds: int
    seed: int


INDEXED = Followup("indexed-results", full.INDEXED,
                   ("outside-if", "borrow512", "writeIndex16", "indexedModule"), 84, 29184)


def results():
    return Followup("result-cost", full.results(),
                    ("self", "bad4096", "tree", "indexedModule", "nestedLet16", "readResult16"),
                    56, 29756)


def baseline(exp=INDEXED):
    meta = json.loads((BASE / exp.source / "host.json").read_text())
    texts = exp.study.corpus()
    hashes = full.verify(meta, texts, exp.study.rounds, exp.study)
    return meta, texts, hashes


def run(root, folder, exp=INDEXED):
    assert not folder.exists()
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    ref, texts, _ = baseline(exp)
    sp.run(["gcc", "-O2", "-std=c11", "-x", "c", "-", "-o", root / "meter"],
           input=meter(), check=True)
    envs = cli.install(root, cli.KEYS, control=member_host, candidate=exp.study.candidate,
                       marker=exp.study.marker)
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    assert builds == ref["builds"]
    docs = {name: ref["docs"][name] for name in exp.names}
    for name in exp.names:
        for key in cli.KEYS:
            result, stats = measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(result) == docs[name]["answers"][key] and len(stats) == 4
    revision = sp.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(cpu=[0], builds=builds, meter=sha256(meter()).hexdigest(), revision=revision,
                docs=docs, rounds=exp.rounds, seed=exp.seed)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (folder / "run.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for order, turn, name, label in full.schedule(exp.names, exp.rounds, exp.seed):
            if last != (order, turn) and turn % 7 == 0:
                last = order, turn
                stream.flush()
                print(*last, flush=True)
            key = full.profile(label)
            reply, (ns, kib, user, system) = measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(reply) == docs[name]["answers"][key]
            writer.writerow((order, turn, name, label, ns, kib, cli.signature(reply)[:16], user, system))


def report(folder, exp=INDEXED):
    ref, _, hashes = baseline(exp)
    meta = json.loads((folder / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["builds"] == ref["builds"]
    assert meta["meter"] == sha256(meter()).hexdigest()
    assert meta["docs"] == {name: ref["docs"][name] for name in exp.names}
    assert meta["rounds"] == exp.rounds and meta["seed"] == exp.seed
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == HEADER
        for event, row in zip(full.schedule(exp.names, exp.rounds, exp.seed), reader, strict=True):
            arm, j, name, label, ns, kib, sig, user, system = row
            assert event == (arm, int(j), name, label) and event not in points
            assert sig == hashes[name][full.profile(label)]
            cpu = int(user) + int(system)
            assert min(int(user), int(system)) >= 0 and min(int(ns), int(kib), cpu) > 0
            points[event] = int(ns), cpu, int(kib)
    assert len(points) == 2 * len(exp.names) * exp.rounds * 7 == 4704
    print("counts", len(points), exp.rounds)
    print("order cc name metric new/old repeat/old max/min")
    text, group = ("text/", "group/") if exp.study.qualify_failures else ("", "")
    misses, wins = [], 0
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            for name in exp.names:
                spread = []
                for i, metric in enumerate(("wall", "cpu", "rss")):
                    def series(key):
                        return [points[order, j, name, key + "-" + cc][i] for j in range(exp.rounds)]
                    old = series("old")
                    ratios = []
                    for key in ("new", "repeat"):
                        ratio = median(x/y for x, y in zip(series(key), old, strict=True))
                        ratios.append(ratio)
                        if ratio > 1.10:
                            misses.append((order, cc, metric, text + name, key, ratio))
                        if name == "indexedModule" and ratio > 1.05:
                            misses.append((order, cc, metric, group + "self", key, ratio))
                    gap = median(max(x,y)/min(x,y) for x, y in zip(series("repeat"), old, strict=True))
                    spread.append(gap)
                    print(order, cc, name, metric, *(f"{v:.5f}" for v in [*ratios, gap]))
                wins += int(spread[0] > spread[1])
    print("wall_larger", wins, 4 * len(exp.names))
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
    opt.add_argument("--results", action="store_true", help="follow up on call result fields")
    args = opt.parse_args()
    exp = results() if args.results else INDEXED
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, exp)
    report(args.new or args.match, exp)
