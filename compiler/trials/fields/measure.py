"""Pair exact final source with a bit-mask reference and audit end-to-end costs."""

import argparse
from array import array
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.fields.case import ARMS, HERE, MODULES, SEATS, digest, module
from trials.fields.oracle import arithmetic, formula, level, manual, MANUAL
from trials.fields.score import tables
from trials.pick import programs
from trials.repair.native import FLAGS, invoke
from versus_c.calls.measure import environment, read, write
from versus_c.goose.series import summarize

ORDERS = ("repeat", "distinct", "grouped")
SEED, ROUNDS, REPS = 191255, 36, 4096
REFERENCES = (*programs.REFS, "arith")


def final_programs():
    _, matches = tables()
    names, apps, owners = {}, {}, {}
    for m in MODULES:
        for mode in REFERENCES:
            apps[mode + "_" + m] = (m, mode, "")
        for s, (_, series, _) in SEATS.items():
            if series != m[0]:
                continue
            expr, ok = matches[s, m, "final"]
            if ok:
                name = names.setdefault((m, expr), "nova_" + m + "_" + s)
                apps[name] = (m, "nova", expr)
                owners[s, m] = name
    return apps, owners


def source(m, mode, code):
    if mode == "nova":
        return (
            module(m, code)
            + """fn classes(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        dst[i] = rule(xs[i])
        i = i + 1
    }
    return i
}
"""
        )
    if mode == "arith":
        return MANUAL.replace("FORMULA", arithmetic(m))
    if mode in ("c", "cpp"):
        return programs.source(m, mode, code, manual=manual)

    def reference(m, template):
        begin = template.index("    if x == 0")
        end = template.index("\n}", begin)
        ret = "" if mode == "rust" else "return "
        term = ";" if mode == "goose" else ""
        return template[:begin] + "    " + ret + formula(m) + term + template[end:]

    return programs.source(m, mode, code, manual=reference)


def samples():
    assert array("Q").itemsize == 8 and sys.byteorder == "little"
    rng = Random(SEED)
    parts = [rng.sample(range(4096), 4096) for _ in range(8)]
    all_values = sum(parts, [])
    for m in MODULES:
        for order, xs in zip(ORDERS, (parts[0] * 8, all_values, sorted(all_values)), strict=True):
            ys = [level(m, x) for x in xs]
            row = dict(
                module=m,
                order=order,
                count=len(xs),
                inputs=sha256(array("Q", xs)).hexdigest(),
                outputs=sha256(array("Q", ys)).hexdigest(),
            )
            yield (m, order), (xs, ys, row)


def schedule(apps):
    rng = Random(SEED)
    keys = [(name, order) for name in apps for order in ORDERS]
    flips = {}
    for key in keys:
        choices = [0, 1] * (ROUNDS // 2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, (name, order) in enumerate(keys):
            yield dict(round=i, position=j, name=name, order=order, flip=flips[name, order][i])


def collect(tmp, root=None, instrument=False):
    if root and (root.exists() or instrument):
        raise ValueError("use a new path only for release builds")
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    apps, _ = final_programs()
    inputs = dict(samples())
    builds = []
    for name, (m, mode, code) in apps.items():
        if instrument and mode in ("rust", "go"):
            continue
        builds.append(programs.build(tmp / name, m, mode, code, instrument, source=source))
        exe = tmp / name / "app"
        for xs in (
            [],
            [0],
            [1],
            [4095],
            [0, 1, 15, 16, 31, 32, 63, 64, 255, 256, 511, 512, 4095] * 3,
            list(range(4096)),
        ):
            assert invoke(exe, xs)[0] == [level(m, x) for x in xs]
        for order in ORDERS:
            xs, ys, _ = inputs[m, order]
            assert invoke(exe, xs, 2)[0] == ys
    print("checked", len(builds), flush=True)
    if not root:
        return
    env = environment(cpu)
    env.update(seed=SEED, flags=FLAGS, rounds=ROUNDS, reps=REPS, gomaxprocs=os.getenv("GOMAXPROCS"))
    env["versions"]["go"] = sp.check_output(["go", "version"], text=True).strip()
    env["goamd64"] = sp.check_output(["go", "env", "GOAMD64"], text=True).strip()
    root.mkdir()
    write(root / "inputs.csv", [r for _, _, r in inputs.values()])
    write(root / "builds.csv", builds)
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    data = []
    for row in schedule(apps):
        if not row["position"]:
            print("round", row["round"] + 1, flush=True)
        name = row["name"]
        m = apps[name][0]
        xs, ys, _ = inputs[m, row["order"]]
        times, peaks = [0, 0], [0, 0]
        for side in (row["flip"], 1 - row["flip"]):
            app = name if side else "c_" + m
            got, times[side], peaks[side] = invoke(tmp / app / "app", xs, REPS)
            assert got == ys
        data.append(dict(row, ns_c=times[0], ns_app=times[1], peak_c=peaks[0], peak_app=peaks[1]))
    write(root / "timing.csv", data)


def replay(root, verbose=False):
    apps, owners = final_programs()
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["reps"], env["flags"]) == (SEED, ROUNDS, REPS, FLAGS)
    assert read(root / "inputs.csv") == [
        {k: str(v) for k, v in row.items()} for _, (_, _, row) in samples()
    ]
    for row, (name, args) in zip(read(root / "builds.csv"), apps.items(), strict=True):
        assert (row["name"], row["module"], row["mode"]) == (name, *args[:2])
        assert row["source"] == digest(source(*args))
        assert row["driver"] == sha256(programs.DRIVER.read_bytes()).hexdigest()
        assert min(int(row["ns"]), int(row["size"])) > 0

    groups = {}
    for row, plan in zip(read(root / "timing.csv"), schedule(apps), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        x, y, p, q = [int(row[k]) for k in ("ns_c", "ns_app", "peak_c", "peak_app")]
        assert min(x, y, p, q) > 0
        groups.setdefault((row["name"], row["order"]), []).append((x, y, plan["flip"], q))
    stats = {}
    for (name, order), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS and sum(r[2] for r in rows) == ROUNDS // 2
        ratio = median(y / x for x, y, f, q in rows)
        peak = max(q for x, y, f, q in rows)
        stats.setdefault(name, {})[order] = ratio, peak
        if verbose:
            print(
                name,
                order,
                summarize([(x / REPS / 1e6, y / REPS / 1e6, f) for x, y, f, q in rows]),
                peak,
            )
    return owners, stats


def qualifies(observations, limit):
    return set(observations) == set(ORDERS) and all(
        t <= limit and peak <= 32768 for t, peak in observations.values()
    )


def outcomes(costs, owners, stats, limit=1.10, exclude=None):
    for arm in ARMS:
        rows = [r for r in costs if r["arm"] == arm and int(r["block"]) != exclude]
        total = sum(int(r["total"]) for r in rows)
        seats = {r["seat"] for r in rows}
        candidates = [app for (seat, _), app in owners.items() if seat in seats]
        count = sum(qualifies(stats[app], limit) for app in candidates)
        correct = len(candidates)
        yield dict(
            arm=arm,
            total=total,
            n=3 * len(rows),
            correct=correct,
            passed=count,
            cost=round(total / count, 3) if count else None,
        )


def report(root, verbose):
    apps, _ = final_programs()
    costs, _ = tables()
    owners, stats = replay(root, verbose)
    for mode in (*REFERENCES, "nova"):
        data = [v for name, v in stats.items() if apps[name][1] == mode]
        print(
            mode,
            len(data),
            sum(qualifies(v, 1.10) for v in data),
            "intervals (%)",
            *[
                tuple(round((op(v[o][0] for v in data) - 1) * 100, 2) for op in (min, max))
                for o in ORDERS
            ]
            if data
            else (),
        )
    for limit in (1.05, 1.10, 1.20):
        for row in outcomes(costs, owners, stats, limit):
            print(limit, row)
    for block in range(6):
        print(
            "omit",
            block,
            [
                (r["arm"], r["passed"], r["cost"])
                for r in outcomes(costs, owners, stats, exclude=block)
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--check", action="store_true")
    g.add_argument("--sanitize", action="store_true")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args()
    if args.check or args.sanitize or args.new:
        with tempfile.TemporaryDirectory() as d:
            collect(Path(d), args.new, args.sanitize)
    if not (args.sanitize or args.check):
        report(args.new or HERE / "native", args.verbose)
