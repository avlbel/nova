"""Validate the saved word-fact series or run it in a fresh directory."""

import argparse
from array import array
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.assembly import entries
from versus_c.bits.build import build, digest, HERE, invoke
from versus_c.bits.data import EDGES, inputs, plan
from versus_c.bits.factkernels import lower, MODES, source, TASKS
from versus_c.bits.layout import symbol
from versus_c.bits.measure import collect, metadata, print_summary, validate
from versus_c.calls.measure import read, write

ROUNDS, SEED = 24, 191224
SLOTS = dict.fromkeys(TASKS, 0)
NOVA = ("base", "facts")


def pairs():
    for task in TASKS:
        for a, b in [*(("c", m) for m in MODES), NOVA]:
            yield task, task + "_" + a, task + "_" + b


def fixture(name, xs, ks, folder=None):
    assert len(xs) == len(ks) and array("Q").itemsize == 8 and sys.byteorder == "little"
    n = len(xs)
    x, k = array("Q", xs), array("Q", ks)
    counts = [bin(v).count("1") for v in x]
    for task in TASKS:
        y = array("Q", (v + 1 if task == "size" else ks[v] if n >= 65 else 0 for v in counts))
        if folder:
            with (folder / (name + "_" + task)).open("xb") as f:
                for values in (x, k, y):
                    values.tofile(f)
        yield dict(
            name=name,
            op=task,
            n=n,
            x=sha256(x).hexdigest(),
            k=sha256(k).hexdigest(),
            y=sha256(y).hexdigest(),
        )


def fixtures(folder=None):
    return [r for t, xs, ks in inputs() for r in fixture(t, xs, ks, folder)]


def compile_all(tmp, cc, sanitize, algorithm):
    builds, symbols = [], []
    for task in TASKS:
        for mode in MODES:
            if sanitize and mode in ("rust", "go"):
                continue
            path = tmp / (task + "_" + mode)
            row = build(
                path,
                "auto" if mode in NOVA else mode,
                sanitize,
                cc=cc,
                text=source(task, mode),
                single=True,
                lower=lambda _, s: lower(mode, s, algorithm),
            )
            row.update(mode=mode, task=task)
            builds.append(row)
            if sanitize:
                continue
            for record in entries(path / "app", mode, ("popcount",), include_wrapper=False):
                record.update(task=task, addr="", body="")
                if mode in NOVA or mode in ("c", "cpp", "rust"):
                    record.update(symbol(path / "app", record["symbol"]))
                symbols.append(record)
    return builds, symbols


def frontend(algorithm):
    rng = Random(SEED)
    for task in TASKS:
        text = source(task, "base")
        assert text == source(task, "facts")
        for mode in NOVA:
            lower(mode, text, algorithm)
        order = [0, 1] * 50
        rng.shuffle(order)
        for i, flip in enumerate(order):
            ns = {}
            for mode in NOVA[:: 1 - 2 * flip]:
                start = perf_counter_ns()
                lower(mode, text, algorithm)
                ns[mode] = perf_counter_ns() - start
            yield dict(task=task, round=i, flip=flip, base=ns["base"], facts=ns["facts"])


def bench(root, tmp, cc, sanitize, algorithm):
    if root and root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    builds, symbols = compile_all(tmp, cc, sanitize, algorithm)
    data = fixtures(tmp)
    cases = list(data)
    for n in (0, 1, 7, 8, 9, 31, 32, 33, 63, 64, 65, 66, 129):
        xs = (EDGES * 19)[:n]
        cases.extend(fixture(f"edge{n}", xs, list(reversed(xs)), tmp))
    checks = 0
    for r in cases:
        for b in builds:
            if b["task"] == r["op"]:
                invoke(
                    tmp / (r["op"] + "_" + b["mode"]) / "app",
                    0,
                    r["n"],
                    2,
                    tmp / (r["name"] + "_" + r["op"]),
                )
                checks += 1
    print(cc, len(builds), "builds", checks, "checks", flush=True)
    if root:
        env = metadata(cpu, ROUNDS, SEED)
        env.update(cc=cc, slots=SLOTS, algorithm=algorithm)
        timings = list(frontend(algorithm))
        collect(root, tmp, plan(pairs(), ROUNDS, SEED), ROUNDS, env, slots=SLOTS)
        for name, rows in (
            ("inputs", data),
            ("builds", builds),
            ("symbols", symbols),
            ("frontend", timings),
        ):
            write(root / (name + ".csv"), rows)


def report(root, cc, algorithm):
    env = json.loads((root / "env.json").read_text())
    assert env["cc"] == cc and env["slots"] == SLOTS
    assert env.get("algorithm", "auto") == algorithm
    builds, symbols = read(root / "builds.csv"), read(root / "symbols.csv")
    assert [(b["task"], b["mode"]) for b in builds] == [(t, m) for t in TASKS for m in MODES]
    for r in builds:
        task, mode = r["task"], r["mode"]
        text = source(task, mode)
        assert r["driver"] == digest(HERE / "driver.c")
        assert r["source"] == sha256(text.encode()).hexdigest()
        assert int(r["ns"]) > 0 and int(r["size"]) > 0
        if mode in NOVA:
            assert r["lowered"] == sha256(lower(mode, text, algorithm).encode()).hexdigest()
        entries_here = [s for s in symbols if s["mode"] == mode and s["task"] == task]
        assert all(s["binary"] == r["binary"] and int(s["size"]) > 0 for s in entries_here)
        public = "goose_map_popcount" if mode == "goose" else "map_popcount"
        assert sum(s["symbol"] == public for s in entries_here) == 1
    timings = read(root / "frontend.csv")
    assert len(timings) == len(TASKS) * 100
    rng = Random(SEED)
    for task in TASKS:
        order = [0, 1] * 50
        rng.shuffle(order)
        rows = [r for r in timings if r["task"] == task]
        assert [(int(r["round"]), int(r["flip"])) for r in rows] == list(enumerate(order))
        print(task, "frontend us")
        for mode in NOVA:
            ns = [int(r[mode]) for r in rows]
            assert min(ns) > 0
            print(mode, median(ns) / 1000)
    print_summary(validate(root, plan(pairs(), ROUNDS, SEED), ROUNDS, SEED, fixtures=fixtures))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--run", type=Path)
    a.add_argument("--check", action="store_true")
    a.add_argument("--sanitize", action="store_true")
    p.add_argument("--cc", choices=("cc", "clang"), default="cc")
    p.add_argument("--algorithm", choices=("auto", "portable", "swar"), default="auto")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.check or args.sanitize:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args.run, Path(tmp), args.cc, args.sanitize, args.algorithm)
    if not (args.sanitize or args.check):
        suffix = "" if args.algorithm == "auto" else "-" + args.algorithm
        report(args.run or HERE / ("facts-" + args.cc + suffix), args.cc, args.algorithm)
