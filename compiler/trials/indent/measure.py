"""Benchmark the exact successful C outputs frozen by check.py."""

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

import judge
import play

HERE = Path(__file__).parent
SEEDS = (231221, 231222)


def roster():
    sessions = json.loads((HERE / "sessions.json").read_text())
    groups = {}
    for row in csv.DictReader((HERE / "scores.csv").read_text().splitlines()):
        if int(row["wrong"]) == 0:
            k = row["seat"]
            code = sessions[k][int(row["attempt"])]["body"]
            groups.setdefault((row["task"], row["sha"]), []).append((k, code))
    return groups


def new(folder):
    assert os.sched_getaffinity(0) == {0}
    folder.mkdir()
    groups = roster()
    report = {
        "gcc": sp.check_output(["gcc", "--version"], text=True).splitlines()[0],
        "host": platform.platform(),
        "core": 0,
        "seeds": SEEDS,
        "model": next(
            s.split(":")[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
    }
    (folder / "host.json").write_text(json.dumps(report, indent=2) + "\n")
    for seed in SEEDS:
        keys = list(groups)
        random.Random(seed).shuffle(keys)
        with (folder / f"{seed}.csv").open("w") as out:
            w = csv.writer(out, lineterminator="\n")
            w.writerow(
                "task sha pair reverse c_ns nova_ns checksum peak_kib compile_ns size".split()
            )
            for k, sha in keys:
                with tempfile.TemporaryDirectory() as tmp:
                    p = Path(tmp)
                    t = time.perf_counter_ns()
                    assert not play.nova(groups[k, sha][0][1], p)
                    judge.build(k, p)
                    ns = time.perf_counter_ns() - t
                    assert sha256((p / "answer.c").read_bytes()).hexdigest() == sha
                    # A small parent avoids inheriting the Python process high water mark.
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
                        w.writerow(
                            [
                                k,
                                sha,
                                i,
                                *pair.split(),
                                total,
                                rss,
                                ns,
                                (p / "run").stat().st_size,
                            ]
                        )


def match(folder):
    groups = roster()
    for seed in SEEDS:
        expected = list(groups)
        random.Random(seed).shuffle(expected)
        rows = list(csv.DictReader((folder / f"{seed}.csv").read_text().splitlines()))
        assert len(rows) == len(groups) * 48
        for j, (k, sha) in enumerate(expected):
            part = rows[j * 48 : (j + 1) * 48]
            ratios = [[], []]
            for i, r in enumerate(part):
                assert (k, sha) == (r["task"], r["sha"])
                assert i == int(r["pair"]) and i % 2 == int(r["reverse"])
                assert int(r["checksum"]) == sum(judge.expected(k))
                assert int(r["c_ns"]) > 0 and int(r["nova_ns"]) > 0
                ratios[i % 2].append(int(r["nova_ns"]) / int(r["c_ns"]))
            for prop in ("peak_kib", "compile_ns", "size"):
                assert len({r[prop] for r in part}) == 1 and int(part[0][prop]) > 0
            yield seed, k, sha, ratios, int(part[0]["peak_kib"])


def summary(folder):
    gates = {}
    for seed, k, sha, ratios, rss in match(folder):
        gates[seed, sha] = max(map(median, ratios)) if rss <= 32768 else float("inf")
        fmt = []
        for a in ratios:
            q = quantiles(a, method="inclusive")
            fmt.append(
                " ".join(f"{z:.4f}" for z in q) + " " + str(sum(z < 1 for z in a))
            )
        print(seed, k, sha[:10], *fmt, rss)
    for seed in SEEDS:
        for limit in (1.05, 1.10, 1.20):
            for style in ("four", "one", "zero"):
                subset = [
                    r
                    for r in csv.DictReader(
                        (HERE / "scores.csv").read_text().splitlines()
                    )
                    if r["style"] == style and r["final"] == "1"
                ]
                count = sum(
                    r["wrong"] == "0" and gates[seed, r["sha"]] <= limit for r in subset
                )
                total = sum(int(r["input"]) + int(r["output"]) for r in subset)
                print(
                    seed, limit, style, count, round(total / count, 2) if count else "-"
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    args = p.parse_args()
    if args.new:
        new(args.new)
    summary(args.match or args.new)
