"""Warm edit to linked executable. Reuse an unchanged host, rebuild the module."""

import argparse
from collections import defaultdict
from itertools import product
import json
from math import ceil
import os
from pathlib import Path
from random import Random
from statistics import median, mean
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import close_time
from digit_cli import Commands
import digit_time as before
from digit_time import db, direct, COMMON
from journal import invoke, metadata, write

APPS = ("direct", "close")
SEEDS = (2015311, 2015312)
ROUNDS = 32
PAIRS = tuple(
    (a if a in COMMON else p + a, p + "window")
    for p in ("", "cl_")
    for a in ("ir", "c", "window", *COMMON)
)
MODES = tuple(dict.fromkeys(m for pair in PAIRS for m in pair))


def schedule(seed):
    rng = Random(seed)
    keys = list(product(APPS, PAIRS))
    first = {k: rng.sample(range(ROUNDS), ROUNDS // 2) for k in keys}
    for r in range(ROUNDS):
        rng.shuffle(keys)
        for app, pair in keys:
            order = "AB" if r in first[app, pair] else "BA"
            yield r, app, pair, order


def compile_module(path, mode, cli):
    bare = mode.removeprefix("cl_")
    nova = bare in ("window", "ir")
    cc = "gcc" if mode == bare else "clang"
    options = ["--ir-digits"] if bare == "window" else []
    start = perf_counter_ns()
    if nova:
        db.command(
            path,
            sys.executable,
            "-S",
            cli,
            "--library",
            "--opt-ir",
            *options,
            "--emit-c",
            "work.nova",
            "-o",
            "work.c",
        )
    if mode == "goose":
        db.command(
            path,
            "goose",
            "--standalone",
            "--header",
            "go.h",
            "-o",
            "work.c",
            "work.goose",
        )
    mid = perf_counter_ns()
    if mode in ("cpp", "rust"):
        db.module(path, mode, db.FLAGS)
    else:
        lang = "gnu11" if mode == "goose" else "c11"
        db.command(
            path,
            cc,
            *db.FLAGS,
            "-std=" + lang,
            "-I",
            db.HERE,
            "-c",
            "work.c",
            "-o",
            "work.o",
        )
    return start, mid, perf_counter_ns()


def build(path, mode, cli, expected):
    start, mid, end = compile_module(path, mode, cli)
    db.command(
        path,
        "gcc",
        *db.FLAGS,
        "host.o",
        "work.o",
        "-lm",
        "-ldl",
        "-lpthread",
        "-o",
        "ld",
    )
    done = perf_counter_ns()
    assert db.digest(path / "work.o") == expected["obj"]
    assert db.digest(path / "ld") == expected["binary"]
    return dict(
        front=mid - start, object=end - mid, link=done - end, build=done - start
    )


def prepare(root, app, cli):
    source = db.HERE / ("interval19" if app == "direct" else "close19")
    old = {
        r["mode"]: r
        for r in db.runtime.read(source / "builds.csv")
        if r["link"] == "ld"
    }
    inputs = []
    root.mkdir()
    db.command(root, "gcc", "-O2", db.HERE / "journal_run.c", "-o", "run")
    generate = direct.data.samples if app == "direct" else close_time.samples
    for case in generate(root, {}, immutable=MODES):
        if case["n"] == 262144 and case["fmt"] == "bin":
            inputs.append(case)
    assert [{k: str(v) for k, v in c.items()} for c in inputs] == [
        r
        for r in db.runtime.read(source / "inputs.csv")
        if r["n"] == "262144" and r["fmt"] == "bin"
    ]
    assert len(inputs) == 4
    paths = {}
    for mode in MODES:
        path = root / mode
        path.mkdir()
        if app == "direct":
            (path / "host.c").write_text(db.driver())
            src = before.setup(path, mode, variants=("window",))
        else:
            src = close_time.setup(path, mode)
        assert src == old[mode]["source"]
        compile_module(path, mode, cli)
        db.shared(path, before.abi(mode), db.FLAGS)
        assert db.digest(path / "host.o") == old[mode]["host"]
        build(path, mode, cli, old[mode])
        paths[mode, "ld"] = path / "ld"
    for case in inputs:
        path = root / case["key"]
        raw = path.read_bytes()
        model = direct.data.model if app == "direct" else close_time.model
        direct.data.check(paths, path, "bin", model(raw), immutable=MODES, raw=raw)
    return inputs, old


def measure(root, contexts, cli, seed):
    for r, app, pair, order in schedule(seed):
        folder = root / app
        inputs, old = contexts[app]
        row = dict(round=r, app=app, a=pair[0], b=pair[1], order=order)
        # Rotate files identically for both halves of a pair.
        for side in order:
            mode = pair[side == "B"]
            path = folder / mode
            results = build(path, mode, cli, old[mode])
            for i in range(4):
                j = (r + i) % 4
                for field, value in invoke(folder, path / "ld", inputs[j]).items():
                    results[field + str(j)] = value
            row.update({side + k: v for k, v in results.items()})
        yield row


def run(root, folder, seed, match):
    cli = Commands(root).roots["plain"] / "nova01.py"
    contexts = {app: prepare(root / app, app, cli) for app in APPS}
    env = metadata(root / "direct")
    env.update(
        seed=seed,
        rounds=ROUNDS,
        compiler=Commands.new,
        files={k: [s["key"] for s in v[0]] for k, v in contexts.items()},
    )
    if match:
        assert env == json.loads((folder / "env.json").read_text())
        print("matched")
        return
    print("verified both apps", flush=True)
    folder.mkdir()
    (folder / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    write(folder, "timing", measure(root, contexts, cli, seed))


def balance(rows):
    build = median(r["Bbuild"] - r["Abuild"] for r in rows)
    cuts = [
        median(r["Afull" + str(i)] - r["Bfull" + str(i)] for r in rows)
        for i in range(4)
    ]
    gain = mean(cuts)
    return build, gain, max(1, ceil(build / gain)) if gain > 0 else None


def report(folder, seed):
    env = json.loads((folder / "env.json").read_text())
    assert (env["compiler"], env["seed"], env["rounds"]) == (Commands.new, seed, ROUNDS)
    cells = defaultdict(list)
    for r, expected in zip(
        db.runtime.read(folder / "timing.csv"), schedule(seed), strict=True
    ):
        assert (int(r["round"]), r["app"], (r["a"], r["b"]), r["order"]) == expected
        row = {k: int(v) for k, v in r.items() if k[0] in "AB"}
        for side in "AB":
            assert row[side + "build"] == sum(
                row[side + k] for k in ("front", "object", "link")
            )
            for j in "0123":
                assert row[side + "full" + j] > row[side + "kernel" + j] > 0
                assert row[side + "rss" + j] > 0
        row["order"] = r["order"]
        cells[r["app"], r["a"], r["b"]].append(row)
    ok = True
    for (app, a, b), rows in sorted(cells.items()):
        ab, ba = ([r for r in rows if r["order"] == order] for order in ("AB", "BA"))
        k = ROUNDS // 2
        assert len(ab) == len(ba) == k
        cost, gain, n = balance(rows)
        splits = [balance(g) for g in (rows, ab, ba, rows[:k], rows[k:])]
        ratio = median(r["Bbuild"] / r["Abuild"] for r in rows)

        def times(side):
            return [
                round(median(r[side + t] for r in rows) / 1e6, 3)
                for t in ("front", "object", "link", "build")
            ]

        print(
            app,
            a,
            b,
            times("A"),
            times("B"),
            "pct",
            round(100 * (ratio - 1), 2),
            "extra_ms",
            round(cost / 1e6, 3),
            "gain_us",
            round(gain / 1e3, 2),
            "cross",
            [s[2] for s in splits],
            "ms_at_1_100_1000",
            [round((cost - gain * x) / 1e6, 2) for x in (1, 100, 1000)],
        )
        if a == b:
            changes = [
                median(r["Bfull" + j] / r["Afull" + j] for r in rows) for j in "0123"
            ]
            print(
                "self",
                app,
                a,
                "noise",
                not 0.95 <= ratio <= 1.05,
                "full",
                [round((v - 1) * 100, 2) for v in changes],
            )
        if a.removeprefix("cl_") == "ir":
            ok &= all(c - 1000 * g < 0 and g > 0 for c, g, n in splits)
    print("gate 1000", ok)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--repeat", action="store_true")
    p.add_argument("--folder", type=Path)
    opt = p.add_mutually_exclusive_group()
    opt.add_argument("--match", action="store_true")
    opt.add_argument("--new", type=Path)
    args = p.parse_args()
    folder = (
        args.new
        or args.folder
        or db.HERE / ("digit_cost19_repeat" if args.repeat else "digit_cost19")
    )
    seed = SEEDS[args.repeat]
    if args.new or args.match:
        if args.new and (folder.exists() or os.sched_getaffinity(0) != {0}):
            p.error("use taskset -c 0 and a new folder")
        with TemporaryDirectory() as work:
            run(Path(work), folder, seed, args.match)
    report(folder, seed)


if __name__ == "__main__":
    main()
