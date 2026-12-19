"""Audit emitted bytes and measure the incremental and full cost of explanations."""

import argparse
from collections import Counter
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
from impact.why.explain import TraceCompiler, report, brief
from impact.why.measure import TASKS, FORMS, rule, HERE
from trials.fields.case import digest
from trials.repair.play import token_counter
from versus_c.calls.measure import read, write
from versus_c.slices.price import bundles

SEED, ROUNDS = 191265, 40


def inputs():
    return dict(
        corpus=bundles()["corpus"], rules={t + "_" + f: rule(t, f) for t in TASKS for f in FORMS}
    )


def run(text, mode):
    try:
        comp = (Compiler if mode == "base" else TraceCompiler)(text)
        code = comp.build(True)
    except Error as exc:
        return None, str(exc), []
    lines = []
    if mode == "brief":
        lines = [brief(report(comp, k)) for k in comp.trace]
    return comp, code, lines


def audit(data):
    for group, items in data.items():
        for key, text in items.items():
            a, code, _ = run(text, "base")
            b, observed, lines = run(text, "brief")
            assert (a is None) == (b is None) and code == observed
            if a:
                assert a.info == b.info
            reports = [report(b, k) for k in b.trace] if b else []
            counts = Counter(r["evidence"] for rep in reports for r in rep["checks"])
            yield dict(
                group=group,
                key=key,
                source=digest(text),
                accepted=int(a is not None),
                code=digest(code),
                functions=len(reports),
                scalar=sum(r["model"] == "scalar" for r in reports),
                safe=counts["safe"],
                witness=counts["witness"],
                unknown=counts["unknown"],
                description=digest("\n".join(lines)),
            )


def prices(texts):
    tokens = token_counter()
    for key, text in texts.items():
        comp, _, _ = run(text, "trace")
        for bits in (32, 64):
            r = report(comp, "rule", bits)
            short = brief(r)
            scoped = brief(report(comp, "rule", bits, 4095))
            yield dict(
                name=key,
                bits=bits,
                source=tokens(text),
                checks=len(r["checks"]),
                json=tokens(json.dumps(r, ensure_ascii=False, separators=(",", ":"))),
                brief=tokens(short),
                scoped=tokens(scoped),
                sha256=digest(scoped),
            )


def schedule():
    rng = Random(SEED)
    keys = [(g, m) for g in ("corpus", "rules") for m in ("base", "trace", "brief")]
    flips = {}
    for k in keys:
        flip = [0, 1] * (ROUNDS // 2)
        rng.shuffle(flip)
        flips[k] = flip
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for g, m in keys:
            yield dict(pair=i, group=g, mode=m, flip=flips[g, m][i])


def collect(root):
    assert len(os.sched_getaffinity(0)) == 1
    data = inputs()
    root.mkdir()
    write(root / "sources.csv", list(audit(data)))
    write(root / "tokens.csv", list(prices(data["rules"])))
    copies = {"corpus": 1, "rules": 32}
    env = dict(
        seed=SEED,
        rounds=ROUNDS,
        copies=copies,
        cpu=min(os.sched_getaffinity(0)),
        python=platform.python_version(),
    )
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    rows = []
    for plan in schedule():
        texts = list(data[plan["group"]].values()) * copies[plan["group"]]
        times = [0, 0]
        for side in (plan["flip"], 1 - plan["flip"]):
            mode = plan["mode"] if side else "base"
            gc.collect()
            start = perf_counter_ns()
            for text in texts:
                run(text, mode)
            times[side] = perf_counter_ns() - start
        rows.append(dict(plan, base=times[0], variant=times[1]))
    write(root / "timing.csv", rows)


def check(root, verify):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["copies"]) == (SEED, ROUNDS, dict(corpus=1, rules=32))
    data = inputs()
    sources = list(audit(data))
    assert read(root / "sources.csv") == [{k: str(v) for k, v in r.items()} for r in sources]
    for g in data:
        print(
            g,
            {
                k: sum(r[k] for r in sources if r["group"] == g)
                for k in ("accepted", "functions", "scalar", "safe", "witness", "unknown")
            },
        )
    tokens = read(root / "tokens.csv")
    if verify:
        assert tokens == [{k: str(v) for k, v in r.items()} for r in prices(data["rules"])]
    for row in tokens:
        if row["bits"] == "64":
            print(*(row[k] for k in ("name", "json", "brief", "scoped")))
    groups = {}
    for row, plan in zip(read(root / "timing.csv"), schedule(), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        groups.setdefault((row["group"], row["mode"]), []).append(
            (int(row["base"]), int(row["variant"]), int(row["flip"]))
        )
    for (g, m), items in sorted(groups.items()):
        print(
            g,
            m,
            "ms",
            *[round(median(r[k] for r in items) / env["copies"][g] / 1e6, 3) for k in (0, 1)],
            "% all AB BA",
            *[
                round(100 * median(b / a - 1 for a, b, f in items if flip in (None, f)), 2)
                for flip in (None, 0, 1)
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.new:
        collect(args.new)
    check(args.new or HERE / "price", args.verify)
