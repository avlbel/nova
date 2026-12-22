"""Audit an existing corpus and measure complete in-process Nova-to-C generation."""

import argparse
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler, Error
from trials.fields.case import digest
from trials.fields.measure import source, final_programs
from versus_c.calls.measure import read, write
from versus_c.frozen import source as frozen_source
from versus_c.slices.lower import Experiment

HERE = Path(__file__).resolve().parent
SEED, ROUNDS = 191260, 60


def bundles():
    body = {}
    for row in read(HERE.parent / "residue" / "corpus.csv"):
        name = row["file"]
        text = frozen_source(name)
        assert digest(text) == row["source"]
        body[name] = text
    tasks = {k: source(*args) for k, args in final_programs()[0].items() if args[1] == "nova"}
    return dict(corpus=body, submitted=tasks)


def attempt(cls, text):
    try:
        comp = cls(text)
        result = comp.build(True)
        return result, comp.info, len(getattr(comp, "joins", ()))
    except Error as exc:
        return str(exc), None, 0


def audit(all_sources):
    for group, items in all_sources.items():
        for key, text in items.items():
            a, info, _ = attempt(Compiler, text)
            b, new, hits = attempt(Experiment, text)
            assert info == new and bool(hits) == (a != b)
            assert (group == "submitted") == bool(hits), key
            yield dict(
                group=group,
                key=key,
                source=digest(text),
                accepted=int(info is not None),
                base=digest(a),
                mask=digest(b),
                joins=hits,
                old_bytes=len(a.encode()),
                new_bytes=len(b.encode()),
            )


def schedule():
    rng = Random(SEED)
    keys = [(group, mode) for group in ("corpus", "submitted") for mode in ("control", "mask")]
    flips = {}
    for key in keys:
        choices = [0, 1] * (ROUNDS // 2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for key in keys:
            yield dict(pair=i, group=key[0], mode=key[1], flip=flips[key][i])


def collect(root):
    assert len(os.sched_getaffinity(0)) == 1
    all_sources = bundles()
    manifest = list(audit(all_sources))
    root.mkdir()
    write(root / "audit.csv", manifest)
    (root / "env.json").write_text(
        json.dumps(
            dict(
                python=platform.python_version(),
                seed=SEED,
                rounds=ROUNDS,
                cpu=min(os.sched_getaffinity(0)),
            ),
            indent=2,
        )
        + "\n"
    )
    rows = []
    for row in schedule():
        texts = all_sources[row["group"]].values()
        times = [0, 0]
        for side in (row["flip"], 1 - row["flip"]):
            cls = Experiment if side and row["mode"] == "mask" else Compiler
            gc.collect()
            start = perf_counter_ns()
            for text in texts:
                attempt(cls, text)
            times[side] = perf_counter_ns() - start
        rows.append(dict(row, base=times[0], variant=times[1]))
    write(root / "pairs.csv", rows)


def report(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"]) == (SEED, ROUNDS)
    manifest = list(audit(bundles()))
    assert read(root / "audit.csv") == [{k: str(v) for k, v in row.items()} for row in manifest]
    groups = {}
    for row, expected in zip(read(root / "pairs.csv"), schedule(), strict=True):
        assert all(row[k] == str(v) for k, v in expected.items())
        groups.setdefault((row["group"], row["mode"]), []).append(
            (int(row["base"]), int(row["variant"]), int(row["flip"]))
        )
    for group in ("corpus", "submitted"):
        subset = [r for r in manifest if r["group"] == group]
        print(
            group,
            len(subset),
            {k: sum(r[k] for r in subset) for k in ("accepted", "joins", "old_bytes", "new_bytes")},
        )
    for key, rows in sorted(groups.items()):
        print(
            *key,
            "ms",
            *[round(median(r[k] for r in rows) / 1e6, 3) for k in (0, 1)],
            "delta%, AB, BA",
            *[
                round(100 * median(b / a - 1 for a, b, f in rows if flip in (None, f)), 2)
                for flip in (None, 0, 1)
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if args.new:
        collect(args.new)
    report(args.new or HERE / "price")
