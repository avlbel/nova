"""Two seeded series. An exact whole-executable duplicate reuses the same pairs."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
from statistics import median, quantiles
import subprocess as sp
import tempfile
import time

from desk import HERE, restore, play
from results import rows, STYLES, price
import judge

SEEDS = (231223, 231224)


def roster():
    sessions = json.loads((HERE / "sessions.json").read_text())
    groups = {}
    for row in rows():
        if row["wrong"] == "0" and row["final"] == "1":
            task, sha = row["task"], row["sha"]
            source = restore(task, row["style"], sessions[row["seat"]][-1]["body"])
            groups.setdefault((task, sha), source)
    return groups


def order(groups, seed):
    keys = list(groups)
    random.Random(seed).shuffle(keys)
    return keys


def new(folder):
    assert os.sched_getaffinity(0) == {0}
    folder.mkdir()
    host = {
        "gcc": sp.check_output(["gcc", "--version"], text=True).splitlines()[0],
        "system": platform.platform(),
        "core": 0,
        "seeds": SEEDS,
        "model": next(
            s.split(":")[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
    }
    (folder / "host.json").write_text(json.dumps(host, indent=2) + "\n")
    groups = roster()
    for seed in SEEDS:
        seen = {}
        with (
            (folder / f"{seed}.csv").open("w") as out,
            (folder / f"{seed}-build.csv").open("w") as log,
        ):
            w = csv.writer(out, lineterminator="\n")
            info = csv.writer(log, lineterminator="\n")
            info.writerow("task sha exe compile_ns size".split())
            w.writerow("task exe pair reverse c_ns nova_ns checksum peak_kib".split())
            for key in order(groups, seed):
                task, sha = key
                with tempfile.TemporaryDirectory() as tmp:
                    p = Path(tmp)
                    t = time.perf_counter_ns()
                    assert not play.nova(groups[key], p)
                    judge.build(task, p)
                    ns = time.perf_counter_ns() - t
                    assert sha256((p / "answer.c").read_bytes()).hexdigest() == sha
                    data = (p / "run").read_bytes()
                    exe = sha256(data).hexdigest()
                    info.writerow([task, sha, exe, ns, len(data)])
                    if (task, exe) in seen:
                        assert data == seen[task, exe]
                        continue
                    seen[task, exe] = data
                    raw = sp.check_output(
                        ["sh", "-c", './run "$1"; exit $?', "_", str(seed)],
                        cwd=p,
                        text=True,
                        timeout=30,
                    )
                    *pairs, last = raw.splitlines()
                    assert len(pairs) == 48
                    total, rss = map(int, last.split())
                    for i, pair in enumerate(pairs):
                        w.writerow([task, exe, i, *pair.split(), total, rss])


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def report(folder):
    groups = roster()
    for seed in SEEDS:
        builds = read(folder / f"{seed}-build.csv")
        assert [(r["task"], r["sha"]) for r in builds] == order(groups, seed)
        print(
            seed,
            len(builds),
            median(int(r["compile_ns"]) for r in builds),
            sorted(set(int(r["size"]) for r in builds)),
        )
        links = {(r["task"], r["sha"]): r["exe"] for r in builds}
        keys = list(dict.fromkeys((t, exe) for (t, _), exe in links.items()))
        raw = read(folder / f"{seed}.csv")
        assert len(raw) == 48 * len(keys)
        gates = {}
        for i, key in enumerate(keys):
            chunk = raw[i * 48 : (i + 1) * 48]
            ratios = [[], []]
            expected = sum(judge.expected(key[0]))
            for j, row in enumerate(chunk):
                assert (row["task"], row["exe"]) == key
                assert int(row["pair"]) == j and int(row["reverse"]) == j % 2
                assert (
                    int(row["checksum"]) == expected
                    and int(row["nova_ns"]) > 0
                    and int(row["c_ns"]) > 0
                )
                ratios[j % 2].append(int(row["nova_ns"]) / int(row["c_ns"]))
            (peak,) = {int(r["peak_kib"]) for r in chunk}
            assert peak > 0
            gates[key] = max(map(median, ratios)) if peak <= 32768 else float("inf")
            print(
                key[0],
                key[1][:10],
                peak,
                *(
                    " ".join(f"{z:.4f}" for z in quantiles(a, method="inclusive"))
                    for a in ratios
                ),
            )

        def passed(r):
            t = r["task"]
            return r["wrong"] == "0" and gates[t, links[t, r["sha"]]] <= limit

        for limit in (1.05, 1.10, 1.20):
            for style in STYLES:
                final = [r for r in rows() if r["style"] == style and r["final"] == "1"]
                print(seed, limit, style, price(final, passed))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = argparse.ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    args = opt.parse_args()
    if args.new:
        new(args.new)
    report(args.new or args.match)
