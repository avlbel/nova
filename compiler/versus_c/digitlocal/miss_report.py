"""Apply the predeclared limits before rounding, audit both sides, verify object hashes."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

import miss_time as trial
from miss_time import rt
import footprint


def gates(cc, task, cells):
    def ratios(app, ref):
        return [s[cc, task, order, app, ref][0] for s in cells for order in rt.native.ORDERS]

    assert len(cells) == 2
    limits = {"c": 1.10, "record": 1.10, "local": .95 if (cc, task) == ("clang", "S") else 1.05,
              "mask": 1.05, "window": 1.05}
    worst = {ref: max(ratios("miss", ref)) for ref in limits}
    baseline = ratios("record", "c")
    effect = "faster" if max(baseline) <= .90 else "slower" if min(baseline) >= 1.10 else "small_or_mixed"
    peaks = {mode: max(s[cc, task, order, a, b][role]
                       for s in cells for order in rt.native.ORDERS
                       for a, b in trial.PAIRS
                       for role, name in enumerate((a, b), 1) if mode == name)
             for mode in trial.MODES}
    noise = sum(not .95 <= r <= 1.05 for a, b in trial.PAIRS if a == b for r in ratios(a, b))
    return dict(worst=worst, record=effect, peaks=peaks, noisy=noise,
                passed=peaks["miss"] <= 32768 and all(worst[m] <= v for m, v in limits.items()))


def audit(root, fresh=None):
    with trial.experiment(), patch.object(footprint, "timing", trial):
        runs = [rt.replay(root / name, seed)
                for name, seed in zip(("first", "repeat"), trial.SEEDS, strict=True)]
        assert runs[0][0] == runs[1][0]
        for key, row in runs[0][1].items():
            for field in ("object_hash", "binary", "unit", "size", "object_size",
                          "object_text", "text", "trace"):
                assert row[field] == runs[1][1][key][field], (key, field)
        data = footprint.collect() if fresh else json.loads((root / "instructions.json").read_text())
        footprint.check(data, runs)
        for row in data["rows"]:
            ops = Counter()
            for block in row["symbols"].values():
                ops.update(block)
            print("compare", row["cc"], row["task"], row["mode"],
                  {k: v for k, v in ops.items() if k.startswith(("vpcmp", "vpmovm"))})
        for cc, task in product(rt.CC, rt.TASKS):
            print(cc, task, gates(cc, task, [s for _, _, s in runs]))
        if fresh:
            footprint.save(fresh, data)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=trial.ROOT)
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__ or (args.new and args.new.exists()):
        p.error("keep assertions, use --new only with a fresh file")
    audit(args.root, args.new)
