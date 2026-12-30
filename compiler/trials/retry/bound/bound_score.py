"""Replay the counter bound Wallet experiment with gain required only on GCC batch."""
from argparse import ArgumentParser
from functools import partial
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

from bound_meter import (tasks, CC, ARMS, COMPILE, SEEDS, keys, orders, schedule,
                        reference, table, save_csv, prior)
import route_score as route
import word_score
import tail_score as tail

C, NOVA = ARMS[:2], ARMS[2:]
DIRECT = ("word", "join")
decision = partial(word_score.decision,candidate="bound",bases=DIRECT)
PAIRS = (("inplace", "inplace"), ("inplace", "value"), *product(C, NOVA),
         *((a, "bound") for a in DIRECT))


def save(path, records):
    if path.name in ("costs.csv", "build.csv"):
        records = [dict(r, base="word") for r in records]
    save_csv(path, records)


def process(checks, runs, timings, out):
    assert COMPILE == (29261, 29262) and SEEDS == (29263, 29264)
    with patch.multiple(tail, COUNT=24, BASE="word"), patch.multiple(
            route, ARMS=ARMS, NOVA=NOVA, DIRECT=DIRECT, CANDIDATE="bound", PAIRS=PAIRS,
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
