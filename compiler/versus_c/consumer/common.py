"""Deployment profiles and common checks for the internal caller."""
from hashlib import sha256
import os
from random import Random
from statistics import median, quantiles
import subprocess as sp

from engine import ROOT, TASKS
from versus_c.calls.measure import environment, read, write

TARGET = ["-O3", "-march=haswell", "-fPIE"]
NORMAL = ["-O2", "-fPIE"]
NO_LOOP = {"gcc": "-fno-tree-loop-vectorize", "clang": "-fno-vectorize"}
PROFILES = {f"{cc}-{name}": options
            for cc, flag in NO_LOOP.items()
            for name, options in (("normal", NORMAL), ("haswell", TARGET),
                                  ("scalar", TARGET+[flag]), ("call", TARGET+["-fno-inline"]))}
ROUNDS = 24


def fingerprint(data):
    return sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def sections(path):
    out = sp.check_output(["size", "-A", path], text=True)
    total = sum(int(line.split()[1]) for line in out.splitlines() if line.startswith(".text"))
    assert total > 0
    return total


def schedule(keys, seed):
    assert len(keys) == len(set(keys))
    rng = Random(seed)
    flips = {}
    for key in keys:
        side = [0, 1] * (ROUNDS // 2)
        rng.shuffle(side)
        flips[key] = side
    keys = list(keys)
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, key in enumerate(keys):
            yield i, j, key, flips[key][i]


def summary(rows):
    ratios = [b/a for a, b in rows]
    low, _, high = quantiles(ratios, method="inclusive")
    return median(ratios), low, high


def setup(seed):
    os.sched_setaffinity(0, {0})
    env = environment(0)
    env.update(flags=PROFILES, seed=seed, rounds=ROUNDS)
    return env


def verify(env, seed):
    assert (env["seed"], env["cpu"], env["rounds"], env["flags"]) == (seed, 0, ROUNDS, PROFILES)


def check_row(row, plan):
    assert all(row[k] == str(v) for k, v in plan.items()), (row, plan)
    pair = int(row["ns_a"]), int(row["ns_b"])
    assert min(pair) > 0 and row["flip"] in ("0", "1")
    return pair
