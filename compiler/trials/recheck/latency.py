"""Incremental cost of showing source, from input bytes through the terminal response."""
import argparse
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
from time import perf_counter_ns

from cases import ROOT, case, key, source
from score import evaluate, render
from versus_c.calls.measure import read, write

BASE = ROOT / "related"
ROUNDS = 24


def schedule(seed):
    rng = Random(seed)
    keys = [(task, b) for task in "AB" for b in ("plain", "related")]
    orders = {}
    for pair in keys:
        v = [0, 1] * (ROUNDS // 2)
        rng.shuffle(v)
        orders[pair] = v
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for pos, (task, mode) in enumerate(keys):
            yield dict(round=i, position=pos, task=task, mode=mode, flip=orders[task, mode][i])


def reports():
    data = json.loads((BASE / "reports.json").read_text())
    return {t: data["0"+t] for t in "AB"}


def timed(pair, expected, related):
    raw, spec = pair
    start = perf_counter_ns()
    code, checks = evaluate(raw, spec, run=True, related=related)
    text = render(checks)
    elapsed = perf_counter_ns() - start
    assert code == 1 and text == expected[int(related)]
    assert (checks["builds"], checks["launches"]) == (2, 8)
    return elapsed, key(text)


def run(folder, seed):
    if os.getenv("LANE_SANITIZE"):
        raise ValueError("use score.py --wide --verify for sanitizers")
    folder.mkdir()
    os.sched_setaffinity(0, {0})
    env = dict(cpu=0, platform=platform.platform(), python=platform.python_version(), seed=seed,
               cc=sp.check_output(["cc", "--version"], text=True).splitlines()[0],
               flags=["-std=c11", "-O2"], rounds=ROUNDS)
    (folder / "env.json").write_text(json.dumps(env, indent=2)+"\n")
    answers = reports()
    inputs = {}
    for task in "AB":
        a, b, req, _ = case(0, task, wide=True)
        inputs[task] = ([source(m).encode() for m in (a, b)], req)
        for related in (False, True):
            timed(inputs[task], answers[task], related)
    rows = []
    for row in schedule(seed):
        task = row["task"]
        for i in (row["flip"], 1 - row["flip"]):
            related = i == 1 and row["mode"] == "related"
            ns, digest = timed(inputs[task], answers[task], related)
            row["ns"+"ab"[i]], row["hash"+"ab"[i]] = ns, digest
        rows.append(row)
    write(folder / "timing.csv", rows)


def replay(folder, seed):
    env = json.loads((folder / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["cpu"]) == (seed, ROUNDS, 0)
    answers = reports()
    groups = {}
    for row, conf in zip(read(folder / "timing.csv"), schedule(seed), strict=True):
        assert all(row[k] == str(v) for k,v in conf.items())
        task, mode = conf["task"], conf["mode"]
        for k in "ab":
            related = k == "b" and mode == "related"
            assert row["hash"+k] == key(answers[task][int(related)])
            assert int(row["ns"+k]) > 0
        groups.setdefault((task, mode), []).append((int(row["nsa"]), int(row["nsb"])))
    print("task B A_ms B_ms median_B/A")
    for group, pairs in sorted(groups.items()):
        print(*group, *(f"{median(col)/1e6:.2f}" for col in zip(*pairs)),
              f"{median(b/a for a,b in pairs):.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    seed = 201696 + args.second
    folder = args.new or BASE / ("repeat" if args.second else "first")
    if args.new:
        run(folder, seed)
    replay(folder, seed)
