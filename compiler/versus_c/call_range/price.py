"""Audit generated code and diagnostics. Adjacent AB/BA prices including parsing."""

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
from versus_c.call_range.measure import HERE, first, nova, oracle
from versus_c.call_range.project import ProjectCompiler
from versus_c.calls.measure import read, write
from versus_c.slices.price import bundles

SEED, ROUNDS = 191287, 60
COPIES = {"corpus": 1, "typed": 10}


def inputs():
    return dict(
        corpus=bundles()["corpus"],
        typed={m: nova(code, oracle.MAXIMA[m]) for m, code in first().items()},
    )


def compile_one(text, project, variant):
    try:
        comp = (variant if project else Compiler)(text)
        return comp.build(True), comp.info, len(comp.uses) if project else 0
    except Error as exc:
        return str(exc), None, 0


def audit(data, variant):
    for group, items in data.items():
        for name, text in items.items():
            a, info, _ = compile_one(text, False, variant)
            b, other, hits = compile_one(text, True, variant)
            assert info == other and (a != b) == bool(hits), name
            assert group == "corpus" or hits == 1
            yield dict(
                group=group,
                name=name,
                source=digest(text),
                accepted=int(info is not None),
                base=digest(a),
                project=digest(b),
                hits=hits,
                old_bytes=len(a.encode()),
                new_bytes=len(b.encode()),
            )


def schedule():
    rng = Random(SEED)
    keys = [(g, p) for g in COPIES for p in (0, 1)]
    flips = {k: rng.sample([0, 1] * (ROUNDS // 2), ROUNDS) for k in keys}
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for group, project in keys:
            yield dict(pair=i, group=group, project=project, flip=flips[group, project][i])


def collect(root, variant):
    assert os.sched_getaffinity(0) == {0}
    data = inputs()
    rows = list(audit(data, variant))
    root.mkdir()
    write(root / "audit.csv", rows)
    env = dict(cpu=0, python=platform.python_version(), seed=SEED, rounds=ROUNDS, copies=COPIES)
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    times = []
    for plan in schedule():
        t = [0, 0]
        g = plan["group"]
        batch = list(data[g].values()) * COPIES[g]
        for side in (plan["flip"], 1 - plan["flip"]):
            project = side and plan["project"]
            gc.collect()
            start = perf_counter_ns()
            for src in batch:
                compile_one(src, project, variant)
            t[side] = perf_counter_ns() - start
        times.append(dict(plan, base=t[0], variant=t[1]))
    write(root / "pairs.csv", times)


def report(root, variant):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["copies"]) == (SEED, ROUNDS, COPIES)
    manifest = list(audit(inputs(), variant))
    assert read(root / "audit.csv") == [{k: str(v) for k, v in r.items()} for r in manifest]
    for g in COPIES:
        rows = [r for r in manifest if r["group"] == g]
        print(g, len(rows), sum(bool(r["hits"]) for r in rows), "changed")
        print(
            {
                k: sum(r[k] for r in rows if r["accepted"])
                for k in ("accepted", "hits", "old_bytes", "new_bytes")
            }
        )
    pairs = {}
    for plan, r in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["base"]), int(r["variant"])
        assert min(x, y) > 0
        pairs.setdefault((plan["group"], plan["project"]), []).append((x, y, plan["flip"]))
    for (g, project), rows in sorted(pairs.items()):
        print(
            g,
            "project" if project else "control",
            "ms",
            *[round(median(r[k] for r in rows) / (1e6 * COPIES[g]), 3) for k in (0, 1)],
            "% all AB BA",
            *[
                round(100 * median(y / x - 1 for x, y, f in rows if flip in (None, f)), 2)
                for flip in (None, 0, 1)
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    p.add_argument("--width", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    cls, folder = ProjectCompiler, "price"
    if args.width:
        from versus_c.call_range.width import NarrowCompiler

        cls, folder = NarrowCompiler, "width_price"
    if args.new:
        collect(args.new, cls)
    report(args.new or HERE / folder, cls)
