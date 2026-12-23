"""Record native performance into a fresh directory, or audit a completed run."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import compare as c
from verify import HERE, MASK, oracle

BUILD = "round variant build_ns bytes text"
RUN = "order round doc variant bytes tokens reps load_ns warm_ns kernel_ns hash_ns rss_kib digest wall_ns"
ROUNDS = 24


def fingerprint(name, s):
    if name == "broken":
        # The reference regex restarts on every quote. compare.py runs it in
        # full before the series. Use the closed form here and during replay.
        assert s == '"' + '\\"' * (len(s) // 2)
        n = len(s)

        def rows():
            for i in range(n):
                yield (i, i + 1, 1, i + 1, 0)
            yield (n, n, 1, n + 1, 1)
            yield (n, n, 0, 0, 2)

        tokens = rows()
    else:
        tokens = oracle(s)
    h = 14695981039346656037
    for count, row in enumerate(tokens, 1):
        for x in row:
            h = ((h ^ x) * 1099511628211) & MASK
    return count, format(h, "016x")


def corpus():
    out = {}
    for name, s in c.documents():
        b = s.encode()
        n, h = fingerprint(name, s)
        out[name] = (len(b), n, h, sha256(b).hexdigest())
    return out


def environment():
    info = Path("/proc/cpuinfo").read_text().split("\n\n")[0]

    def first(*cmd):
        return sp.check_output(cmd, text=True, stderr=sp.STDOUT).splitlines()[0]

    return {
        "revision": first("git", "-C", HERE, "rev-parse", "HEAD"),
        "platform": platform.platform(),
        "cpu": [
            x.split(": ", 1)[1]
            for x in info.splitlines()
            if x.startswith(("model name", "flags"))
        ],
        "affinity": sorted(os.sched_getaffinity(0)),
        "python": sys.version.split()[0],
        "tools": {
            key: first(key, "version" if key == "go" else "--version")
            for key in ("gcc", "clang", "g++", "rustc", "go", "goose")
        },
    }


def schedule(rounds, study=c):
    rng = Random(study.SEED)
    points = []
    for r in range(rounds):
        names = [k for k, _ in c.documents()]
        rng.shuffle(names)
        for doc in names:
            keys = list(study.VARIANTS)
            rng.shuffle(keys)
            points.append((r, doc, keys))
    for order in ["ab", "ba"]:
        for r, doc, keys in points:
            for k in keys if order == "ab" else reversed(keys):
                yield order, r, doc, k


def writer(path, fields):
    with path.open("x", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(fields.split())
        yield out


def run(root, save, small, study=c):
    save.mkdir()
    env = environment()
    assert len(env["affinity"]) == 1
    rounds = 1 if small else ROUNDS
    load = (1 if small else 64) * c.MIB
    docs = corpus()
    env.update(docs=docs, rounds=rounds, load=load, seed=study.SEED)
    (save / "host.json").write_text(
        json.dumps(env, indent=2, ensure_ascii=False) + "\n"
    )
    for doc, source in c.documents():
        (root / (doc + ".txt")).write_bytes(source.encode())
    driver = c.compile_driver(root, "measure", c.SRC / "measure.c")
    exes = {}
    rng = Random(study.SEED)
    for out in writer(save / "build.csv", BUILD):
        for r in range(-1, 1 if small else 7):
            keys = list(study.VARIANTS)
            rng.shuffle(keys)
            for key in keys:
                exe, ns = study.build(root, key, driver)
                exes[key] = exe
                text = int(
                    sp.check_output(["size", exe], text=True).splitlines()[1].split()[0]
                )
                if r >= 0:
                    out.writerow((r, key, ns, exe.stat().st_size, text))
            print("build", r, flush=True)

    def point(doc, key, count):
        size, n, h, _ = docs[doc]
        args = [exes[key], root / (doc + ".txt"), str(n), str(count)]
        start = perf_counter_ns()
        p = sp.run(args, capture_output=True, check=True, timeout=60)
        wall = perf_counter_ns() - start
        result = p.stdout.decode().split()
        assert not p.stderr and len(result) == 6 and result[-1] == h, (
            doc,
            key,
            result,
            p.stderr[:300],
        )
        return (size, n, count, *result, wall)

    for doc in docs:
        for key in study.VARIANTS:
            point(doc, key, 1)
    with (save / "run.csv").open("x", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(RUN.split())
        last = None
        for order, r, doc, key in schedule(rounds, study):
            if last != (order, r):
                f.flush()
                last = order, r
                print(order, r, flush=True)
            n = docs[doc][0]
            out.writerow((order, r, doc, key, *point(doc, key, (load + n - 1) // n)))


def read(path, fields):
    with path.open() as f:
        rows = csv.DictReader(f)
        assert rows.fieldnames == fields.split()
        for row in rows:
            assert None not in row and None not in row.values()
            yield row


def verify(save, small, study=c):
    env = json.loads((save / "host.json").read_text())
    docs = corpus()
    assert env["docs"] == {k: list(v) for k, v in docs.items()}
    rounds = 1 if small else ROUNDS
    load = (1 if small else 64) * c.MIB
    assert (env["rounds"], env["load"], env["seed"]) == (rounds, load, study.SEED)
    assert len(env["affinity"]) == 1
    builds = {}
    rng = Random(study.SEED)
    rows = read(save / "build.csv", BUILD)
    for r in range(-1, 1 if small else 7):
        keys = list(study.VARIANTS)
        rng.shuffle(keys)
        if r >= 0:
            for k in keys:
                b = next(rows)
                assert (int(b["round"]), b["variant"]) == (r, k)
                values = [int(b[x]) for x in ("build_ns", "bytes", "text")]
                assert values[0] > 0 and values[1] >= values[2] > 0
                builds.setdefault(k, []).append(values)
    assert not list(rows)
    for k in study.VARIANTS:
        ns, size, text = map(median, zip(*builds[k]))
        print(k, round(ns / 1e6, 2), size, text)
    results = {}
    for row, point in zip(
        read(save / "run.csv", RUN), schedule(rounds, study), strict=True
    ):
        order, r, doc, key = point
        assert (row["order"], int(row["round"]), row["doc"], row["variant"]) == point
        n, tokens, h, _ = docs[doc]
        reps = (load + n - 1) // n
        assert (
            int(row["bytes"]),
            int(row["tokens"]),
            int(row["reps"]),
            row["digest"],
        ) == (n, tokens, reps, h)
        load_ns, warm, ns, end, rss, wall = (
            int(row[field])
            for field in (
                "load_ns",
                "warm_ns",
                "kernel_ns",
                "hash_ns",
                "rss_kib",
                "wall_ns",
            )
        )
        assert ns > 0 and rss > 0 and wall >= load_ns + warm + ns + end
        results[point] = (ns / (n * reps), rss)
    print("order doc variant ns/B rssKiB vs p25 p50 p75 wins")
    for order in ("ab", "ba"):
        for doc in docs:
            for key in study.VARIANTS:
                times, peaks = zip(
                    *(results[order, r, doc, key] for r in range(rounds))
                )
                base = study.baseline(key)
                ratios = [
                    a / results[order, r, doc, base][0] for r, a in enumerate(times)
                ]
                quart = (
                    quantiles(ratios, n=4, method="inclusive")
                    if rounds > 1
                    else ratios * 3
                )
                print(
                    order,
                    doc,
                    key,
                    round(median(times), 4),
                    median(peaks),
                    base,
                    *(round(x, 4) for x in quart),
                    sum(x < 1 for x in ratios),
                )

    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", type=Path)
    group.add_argument("--match", type=Path)
    p.add_argument("--small", action="store_true")
    args = p.parse_args()
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, args.small)
    verify(args.match or args.new, args.small)
