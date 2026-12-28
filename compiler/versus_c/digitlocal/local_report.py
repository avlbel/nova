"""Audit the local counter schedule, gates and static instruction counts."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

import local_time as trial
from local_time import rt
import footprint


def gates(cc, task, cells):
    def ratios(app, ref):
        return [s[cc, task, order, app, ref][0] for s in cells for order in rt.native.ORDERS]

    assert len(cells) == 2
    mask = max(ratios("local", "mask"))
    window = max(ratios("local", "window"))
    c = max(ratios("local", "c"))
    wide = max(ratios("local", "wide"))
    peak = max(s[cc, task, order, app, ref][i]
               for s in cells for order in rt.native.ORDERS
               for app, ref in trial.PAIRS
               for i, mode in enumerate((app, ref), 1) if mode == "local")
    controls = [r for mode in ("c", "window", "local") for r in ratios(mode, mode)]
    noisy = sum(not .95 <= r <= 1.05 for r in controls)
    return dict(mask=mask, window=window, c=c, wide=wide, peak=peak, noisy=noisy,
                pass_mask=mask <= (.90 if (cc, task) == ("gcc", "S") else 1.05),
                pass_window=window <= (.90 if (cc, task) == ("clang", "T") else 1.05),
                pass_c=c <= 1.10, pass_peak=peak <= 32768)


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
        print("cc task mode vpmovzxdq vpmovsxdq vpaddd vpaddq")
        for row in data["rows"]:
            ops = Counter()
            for block in row["symbols"].values():
                ops.update(block)
            print(row["cc"], row["task"], row["mode"],
                  *(ops[k] for k in ("vpmovzxdq", "vpmovsxdq", "vpaddd", "vpaddq")))
        for cc, task in product(rt.CC, rt.TASKS):
            print(cc, task, gates(cc, task, [s for _, _, s in runs]))
        if fresh:
            footprint.save(fresh, data)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--root", type=Path, default=trial.ROOT)
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__ or args.new and args.new.exists():
        p.error("keep assertions, use a fresh path")
    audit(args.root, args.new)
