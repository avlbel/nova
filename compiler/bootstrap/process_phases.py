"""Measure independent fresh launches and repeated checks within each B4 profile."""

from argparse import ArgumentParser
from collections import Counter
import csv
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

import guard_time
import host
import indexed_cpu
import member_host
import node_study
import snapshot_cli as cli
import verify

BASE = Path(__file__).resolve().parent
WORKER = (BASE / "process_worker.py").read_text()
ARGS = ["--library", "--check", "--diagnostics=json", "sample.nova"]
NAMES = indexed_cpu.results().names
KEYS = cli.OLD + cli.NEW
LABELS = tuple(product(KEYS, ("fresh", "worker"), (1, 2)))
ROUNDS, SEED = 64, 29864
STEPS = ("before", "import", "first", "second", "third", "fourth", "fifth")
HEADER = ["order", "round", "name", "key", "mode", "copy", "answer",
          "ns", "user_us", "system_us", "kib"] + [
              p + suffix for p in STEPS for suffix in ("_ns", "_cpu_ns")]


def meter():
    # Keep CLOCK_MONOTONIC's origin for comparison with the child.
    src = indexed_cpu.meter()
    marker = b'%lld %ld %lld %lld'
    assert src.count(marker) == src.count(b'user, system_time)') == 1
    return src.replace(marker, marker + b' %lld').replace(
        b'user, system_time)', b'user, system_time, start)')


def build(root, cc="gcc", sanitize=False):
    flags = ["-O2", "-std=c11", "-Wall", "-Wextra", "-Werror"]
    if sanitize:
        flags.extend([*verify.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, *flags, "-x", "c", "-", "-o", root / "meter"], input=meter(), check=True)
    if sanitize:
        code = (root / "meter").read_bytes()
        assert b"__asan_" in code and b"__ubsan_" in code


def schedule(rounds):
    rng = Random(SEED)
    for turn in range(rounds):
        if turn % len(LABELS) == 0:
            rows = {}
            for name in NAMES:
                items, shifts = list(LABELS), list(range(len(LABELS)))
                rng.shuffle(items)
                rng.shuffle(shifts)
                rows[name] = items, shifts
        names = list(NAMES)
        rng.shuffle(names)
        for order in ("ab", "ba"):
            for name in names:
                items, shifts = rows[name]
                i = shifts[turn % len(LABELS)]
                block = items[i:] + items[:i]
                for label in block if order == "ab" else reversed(block):
                    yield order, turn, name, *label


def unpack_worker(data, expected, start):
    before, after, calls = json.loads(data)
    assert len(calls) == 5
    times = [before[0] - start, before[1], after[0] - before[0], after[1] - before[1]]
    for (elapsed, cpu), status, out, err in calls:
        code = json.loads(err)["code"] if status else "ok"
        assert [code, status, out, err] == expected
        times.extend([elapsed, cpu])
    assert len(times) == 14 and all(type(n) is int and n > 0 for n in times)
    return times


def validate(mode, values):
    ns, user, system, kib, *times = values
    cpu = 1000 * (user + system)
    assert min(user, system) >= 0 and min(ns, kib, cpu) > 0 and len(times) == 14
    if mode == "fresh":
        assert times == [0] * 14
    else:
        assert mode == "worker" and min(times) > 0
        # Require a positive remainder even after truncation to microseconds.
        assert sum(times[::2]) < ns and sum(times[1::2]) < cpu


def measure(root, folder, env, body, expected, mode):
    (folder / "sample.nova").write_bytes(body)
    script = ["nova01.py"] if mode == "fresh" else ["-c", WORKER]
    cmd = [root / "meter", root / "point", sys.executable, "-S", *script, *ARGS]
    child = sp.run(cmd, cwd=folder, env=env, capture_output=True, timeout=60)
    ns, kib, user, system, start = map(int, (root / "point").read_text().split())
    if mode == "fresh":
        code = json.loads(child.stderr)["code"] if child.returncode else "ok"
        assert guard_time.unpack((code, child.returncode, child.stdout, child.stderr)) == expected
        times = [0] * 14
    else:
        assert child.returncode == 0 and not child.stderr, child.stderr[-600:]
        times = unpack_worker(child.stdout, expected, start)
    values = ns, user, system, kib, *times
    validate(mode, values)
    return values


def metadata(ref, rounds):
    return dict(cpu=[0], builds=ref["builds"], docs={n: ref["docs"][n] for n in NAMES},
                python=ref["python"], versions=ref["versions"], rounds=rounds, seed=SEED,
                worker=sha256(WORKER.encode()).hexdigest(), meter=sha256(meter()).hexdigest())


def run(root, folder, rounds):
    assert not folder.exists() and os.sched_getaffinity(0) == {0}
    assert os.environ["PYTHONHASHSEED"] == "0"
    exp = indexed_cpu.results()
    ref, texts, signatures = indexed_cpu.baseline(exp)
    build(root)
    envs = cli.install(root, cli.KEYS, control=member_host, candidate=exp.study.candidate,
                       marker=exp.study.marker)
    assert {k: node_study.hashes(root / k) for k in cli.KEYS} == ref["builds"]
    assert sys.version.split()[0] == ref["python"]
    assert [sp.check_output([cc, "--version"], text=True).splitlines()[0]
            for cc in ("gcc", "clang")] == ref["versions"]
    meta = metadata(ref, rounds)
    meta["revision"] = sp.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()

    def point(name, key, mode):
        return measure(root, root / key, envs[key], texts[name], meta["docs"][name]["answers"][key], mode)

    for name, key, mode in product(NAMES, KEYS, ("fresh", "worker")):
        point(name, key, mode)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (folder / "run.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for event in schedule(rounds):
            order, turn, name, key, mode, copy = event
            if (order, turn) != last:
                stream.flush()
                last = order, turn
                print(*last, flush=True)
            writer.writerow([*event, signatures[name][key], *point(name, key, mode)])


def read(folder, rounds):
    ref, _, signatures = indexed_cpu.baseline(indexed_cpu.results())
    meta = json.loads((folder / "host.json").read_text())
    assert len(meta.pop("revision")) == 40 and meta == metadata(ref, rounds)
    points = {}
    with (folder / "run.csv").open() as stream:
        rows = csv.reader(stream)
        assert next(rows) == HEADER
        for event, row in zip(schedule(rounds), rows, strict=True):
            order, turn, name, key, mode, copy, sig, *raw = row
            assert event == (order, int(turn), name, key, mode, int(copy)) and event not in points
            assert sig == signatures[name][key]
            values = tuple(map(int, raw))
            validate(mode, values)
            points[event] = values
    assert len(points) == rounds * 192
    return points


def metrics(fresh, worker):
    for unit, j in (("wall", 0), ("cpu", 1)):
        def total(v):
            return v[0] if not j else 1000 * (v[1] + v[2])

        durations = worker[4+j::2]
        yield unit, "fresh", total(fresh)
        yield unit, "worker", total(worker)
        for name, value in zip(STEPS, durations, strict=True):
            yield unit, name, value
        yield unit, "warm", sum(durations[3:]) / 4
        yield unit, "start", sum(durations[:3])
        yield unit, "load_fraction", sum(durations[:2]) / sum(durations[:3])
        yield unit, "remaining", total(worker) - sum(durations)
    yield "rss", "fresh", fresh[3]
    yield "rss", "worker", worker[3]


def report(folder, rounds):
    points = read(folder, rounds)
    print("counts", len(points), 3 * len(points))
    print("order key name unit phase median1 median2 second/first spread")
    counts = {v: Counter() for v in ("old", "new")}
    for order, key, name in product(("ab", "ba"), KEYS, NAMES):
        group = counts[key.split("-")[0]]
        values = {}
        for turn, copy in product(range(rounds), (1, 2)):
            for unit, phase, value in metrics(*(points[order, turn, name, key, mode, copy]
                                                for mode in ("fresh", "worker"))):
                values.setdefault((unit, phase), ([], []))[copy - 1].append(value)
        gaps = {}
        for (unit, phase), (one, two) in values.items():
            ratios = [b / a for a, b in zip(one, two, strict=True)]
            ratio, gap = median(ratios), median(max(a,b) / min(a,b) for a,b in zip(one,two,strict=True))
            gaps[unit, phase] = gap
            left, right = median(one), median(two)
            print(order, key, name, unit, phase, *(f"{v:.7f}" for v in (left, right, ratio, gap)))
            if unit == "wall" and phase in ("fresh", "second", "warm"):
                group[phase] += int(not 0.90 <= ratio <= 1.10)
        for unit in ("wall", "cpu"):
            for phase in ("second", "warm"):
                group[unit, phase] += int(gaps[unit, phase] < gaps[unit, "fresh"])
    for version, count in counts.items():
        print("smaller", version, *(count[u, p] for u in ("wall", "cpu") for p in ("second", "warm")))
        print("outside", version, *(count[p] for p in ("fresh", "second", "warm")))


def smoke(root, sanitize):
    host.build(root / "python", None)
    env = dict(os.environ, PYTHONHASHSEED="0")
    ref, texts, _ = indexed_cpu.baseline(indexed_cpu.results())
    for cc in (("gcc", "clang") if sanitize else ("gcc",)):
        build(root, cc, sanitize)
        for name in ("bad4096", "readResult16"):
            for mode in ("fresh", "worker"):
                measure(root, root / "python", env, texts[name], ref["docs"][name]["answers"]["python"], mode)
        print(cc, "verified 12 calls")
    ok = ["ok", 0, "", ""]
    row = [[10, 4], 0, "", ""]
    for changes in ((0, [0, 4]), (0, [4, -1]), (1, 1), (2, "text"), (3, "error"), (1, 2)):
        damaged = row.copy()
        damaged[changes[0]] = changes[1]
        try:
            unpack_worker(json.dumps([[5, 5], [6, 6], [row] * 4 + [damaged]]), ok, 1)
        except (AssertionError, json.JSONDecodeError):
            continue
        raise AssertionError("altered call accepted")
    print("rejected 6 faults")
    slots = Counter((e[0], *e[2:], i % 16) for i, e in enumerate(schedule(ROUNDS)))
    assert len(slots) == 2 * len(NAMES) * len(LABELS) ** 2 and set(slots.values()) == {4}
    print("balanced", sum(slots.values()))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    mode.add_argument("--smoke", type=Path)
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    if args.smoke:
        smoke(args.smoke.resolve(), args.sanitize)
    else:
        if args.sanitize:
            opt.error("--sanitize requires --smoke")
        rounds = 1 if args.pilot else ROUNDS
        if args.new:
            with tempfile.TemporaryDirectory() as work:
                run(Path(work), args.new, rounds)
        report(args.new or args.match, rounds)
