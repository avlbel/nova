"""Replay the one-word Wallet experiment with gain required only on GCC batch."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

from word_meter import (tasks, CC, ARMS, COMPILE, SEEDS, keys, orders, schedule,
                        reference, table, save_csv, prior)
import route_score as route
import tail_score as tail

C, NOVA = ARMS[:2], ARMS[2:]
DIRECT = ("route", "join")
GAIN = ("batch", "gcc")
PAIRS = (("inplace", "inplace"), ("inplace", "value"), *product(C, NOVA),
         *((a, "word") for a in DIRECT))


def decision(rows, overview, direct, build, *, candidate="word", bases=DIRECT):
    pairs = {(r["task"], r["cc"], r["base"]): r for r in direct}
    assert len(pairs) == len(direct) and set(pairs) == set(product(tasks, CC, bases))
    # Keep the first direct median. The maximum must cover both direct comparisons.
    gates = [dict(pairs[t, cc, bases[0]], worst=max(pairs[t, cc, a]["worst"] for a in bases))
             for t, cc in product(tasks, CC)]
    result = tail.decision(rows, overview, gates, build, candidate=candidate, gain_at=GAIN)
    for t in tasks:
        for a in bases:
            result[t][a + "_max"] = all(pairs[t, cc, a]["worst"] <= tail.HIGH for cc in CC)
    result["batch"]["gcc_"+bases[0]+"_median"] = pairs["batch", "gcc", bases[0]]["mid"] <= tail.LOW
    result["overall"] = {field: all(result[t][field] for t in tasks)
                         for field in ("direct", "hypothesis", "all_pass")}
    return result


def save(path, records):
    if path.name in ("costs.csv", "build.csv"):
        records = [dict(r, base="route") for r in records]
    save_csv(path, records)


def process(checks, runs, timings, out):
    assert COMPILE == (29241, 29242) and SEEDS == (29243, 29244)
    with patch.multiple(tail, COUNT=48, BASE="route"), patch.multiple(
            route, ARMS=ARMS, NOVA=NOVA, DIRECT=DIRECT, CANDIDATE="word", PAIRS=PAIRS,
            COMPILE=COMPILE, SEEDS=SEEDS, orders=orders, schedule=schedule, keys=keys,
            reference=reference, prior=prior, table=table, save_csv=save, decision=decision):
        return route.process(checks, runs, timings, out)


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("checks", "runs", "timings", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    print(json.dumps(process(args.checks, args.runs, args.timings, args.out), sort_keys=True))
