"""Replay both Wallet loops with separate route/join and route/base comparisons."""
from argparse import ArgumentParser
from collections import Counter
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import re
from statistics import median
from unittest.mock import patch

from route_meter import (tasks, CC, ARMS, COMPILE, SEEDS, keys, schedule, orders,
                         reference, table, save_csv, prior)
import tail_score as tail

C, NOVA = ARMS[:2], ARMS[2:]
DIRECT = ("join", "base")
CANDIDATE = "route"
PAIRS = (("inplace", "inplace"), ("inplace", "value"), *product(C, NOVA),
         *((a, "route") for a in DIRECT))


def summaries(rows):
    for t, cc, a in product(tasks, CC, DIRECT):
        group = [r for r in rows if (r["task"], r["cc"], r["base"], r["name"]) == (t, cc, a, CANDIDATE)]
        assert len(group) == 24
        ratios = [r["ratio"] for r in group]
        yield dict(task=t, cc=cc, base=a, name=CANDIDATE, n=len(group), low=min(ratios),
                   mid=median(ratios), worst=max(ratios), above=sum(x > tail.HIGH for x in ratios),
                   AB=max(r["AB"] for r in group), BA=max(r["BA"] for r in group),
                   peak=max(r["peak"] for r in group), missing=any(r["missing"] for r in group))


def decision(rows, overview, direct, build):
    pairs = {(r["task"], r["cc"], r["base"]): r for r in direct}
    assert len(pairs) == len(direct) and set(pairs) == set(product(tasks, CC, DIRECT))
    # Only route/join must improve by 5%. The regression limit applies to both pairs.
    gates = []
    for t, cc in product(tasks, CC):
        join, base = pairs[t, cc, "join"], pairs[t, cc, "base"]
        gates.append(dict(join, worst=max(join["worst"], base["worst"])))
    result = tail.decision(rows, overview, gates, build, candidate=CANDIDATE)
    for t, verdict in result.items():
        verdict["join_median"] = all(pairs[t, cc, "join"]["mid"] <= tail.LOW for cc in CC)
        for a in DIRECT:
            verdict[a + "_max"] = all(pairs[t, cc, a]["worst"] <= tail.HIGH for cc in CC)
    return result


def process(checks, runs, timings, out):
    refs = reference(checks)
    assert Counter(refs.keys()) == Counter(keys()) == Counter(product(tasks, CC, tail.BLOCKS, ARMS))
    for k, r in refs.items():
        assert r["public"] == (1 if k[-1] in C else 26) and r["text"] > 0
        assert all(re.fullmatch("[0-9a-f]{64}", r[f]) for f in ("source", "object", "exports"))
    assert any(refs[t, cc, b, CANDIDATE]["object"] != refs[t, cc, b, DIRECT[0]]["object"]
               for t, cc, b in product(tasks, CC, tail.BLOCKS))
    assert tail.environment(runs) == tail.environment(timings)
    with patch.multiple(tail, ARMS=ARMS, NOVA=NOVA, PAIRS=PAIRS, COMPILE=COMPILE,
                        SEEDS=SEEDS, orders=orders, schedule=schedule, keys=keys, table=table):
        prices, build = tail.costs(runs, refs)
        rows = tail.execution(timings, refs, prior(), candidate=CANDIDATE)
        overview = list(tail.summarize([r for r in rows if r["base"] in C], False))
    direct = list(summaries(rows))
    result = decision(rows, overview, direct, build)
    out.mkdir()
    for name, records in (("costs", prices), ("build", build), ("cells", rows),
                          ("overview", overview), ("direct", direct)):
        save_csv(out/(name + ".csv"), [{k: float(v) if isinstance(v, Fraction) else v
                                        for k, v in r.items()} for r in records])
    (out/"result.json").write_text(json.dumps(result, sort_keys=True, indent=1) + "\n")
    return result


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("checks", "runs", "timings", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    print(json.dumps(process(args.checks, args.runs, args.timings, args.out), sort_keys=True))
