"""Measure registered short lengths with the original driver and verify by position."""
import argparse
import csv
from itertools import groupby
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import tempfile

from common import ROOT, TASKS, ROUNDS, check_row, fingerprint, read, schedule, setup, verify, write
from positions import FORMULAS, digest, per_index
import timed

SEEDS = (201719, 201720)
PROFILES = ("gcc-normal", "gcc-haswell", "clang-normal", "clang-haswell")
REPS = {n: timed.REPS.get(n, 131072) for n in (*range(66), 1024, 8191)}
EXTERNAL = (1, 3, 7, 15, 16, 23, 31, 32, 63, 64, 1024, 8191)
CONTROL = (("c", "c"), ("base", "base"), ("base", "early"), ("base", "shared"))
PAIRS = CONTROL + (("map", "early"), ("early", "shared"), ("c", "early"),
                   ("c", "shared"), ("small", "early"), ("small", "shared"))
SEPARATE = ("rust", "safe", "fast", "blood")


def matrix():
    for profile in PROFILES:
        for task in TASKS:
            modes = ("c", "base", "early", "shared")
            if task != "branch":
                modes += ("map", "small")
                if profile == "gcc-haswell":
                    modes += timed.foreign.MODES
            yield profile, task, modes


def sequence(seed):
    keys = []
    for profile, task, modes in matrix():
        wide = profile.endswith("-haswell") and task != "branch"
        for n in (REPS if wide else timed.REPS):
            pairs = CONTROL if task == "branch" else PAIRS
            if wide and n in timed.EXTRA:
                keys.extend((profile, task, n, "sorted", a, b) for a, b in pairs)
            if n in EXTERNAL:
                pairs += tuple(("c", m) for m in modes if m in timed.foreign.MODES)
            keys.extend((profile, task, n, "fresh", a, b) for a, b in pairs)
    for i, j, (profile, task, n, order, a, b), flip in schedule(keys, seed):
        yield dict(round=i, position=j, profile=profile, task=task, n=n, order=order, a=a, b=b, flip=flip)


def inputs(seed):
    rng = Random(seed)
    for n, reps in REPS.items():
        fresh = [rng.getrandbits(64) for _ in range(n)]
        for order, xs in (("fresh", fresh), ("sorted", sorted(fresh))):
            if order == "sorted" and n not in timed.EXTRA:
                continue
            for task in TASKS:
                if task != "branch" or (n in timed.REPS and order == "fresh"):
                    yield (task, n, order), reps, xs


def verify_inputs(root, seed):
    for row, (key, reps, xs) in zip(read(root/"inputs.csv"), inputs(seed), strict=True):
        task, n, order = key
        assert (row["task"], int(row["n"]), row["order"], int(row["reps"])) == (*key, reps)
        assert row["data"] == digest([n, reps]+xs)
        fn = FORMULAS[task]
        check = per_index(xs, fn, 5)[0]
        total, src, dst = per_index(xs, fn, reps)
        assert row["output"] == digest([check, total]+src+dst)


def verify_builds(root, price=None):
    old = {(r["profile"], r["task"], r["mode"]): r for r in read(ROOT/"first/builds.csv")}
    keys = ((p, t, m) for p, t, modes in matrix() for m in modes)
    builds = {}
    for key, r in zip(keys, read(root/"builds.csv"), strict=True):
        profile, task, mode = key
        assert key == (r["profile"], r["task"], r["mode"])
        assert r["source"] == fingerprint(timed.source(task, mode))
        assert r["unit"] == fingerprint(timed.unit(task, mode))
        assert len(bytes.fromhex(r["binary"])) == len(bytes.fromhex(r["obj"])) == 32
        assert 0 < int(r["text"]) < int(r["bytes"]) and int(r["build_ns"]) > 0
        if mode not in ("early", "shared"):
            assert r["source"] == old[key]["source"] and r["unit"] == old[key]["unit"]
            if r["obj"] != old[key]["obj"]:
                assert mode in SEPARATE, key
                print("different object from first", *key)
        if task == "branch" and mode in ("early", "shared"):
            assert all(r[k] == builds[profile, task, "base"][k] for k in ("unit", "obj", "binary"))
        if price is not None and mode in ("base", "early", "shared"):
            assert r["obj"] == price[task, mode, profile]["digest"]
        builds[key] = r
    return builds


def build(tmp, san):
    sets = {t: list(timed.probes(t)) for t in TASKS}
    for profile, task, modes in matrix():
        for mode in modes:
            if san and mode in SEPARATE:
                continue
            folder = tmp / f"{profile}-{task}-{mode}"
            row = timed.compile_one(folder, profile, task, mode, san)
            for args in sets[task]:
                timed.invoke(folder/"app", *args)
            yield (profile, task, mode), (folder/"app", row)


def measure(root, seed, apps, samples):
    fields = (*next(sequence(seed)), "ns_a", "ns_b", "peak_a", "peak_b")
    with (root/"timing.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, fields, lineterminator="\n")
        writer.writeheader()
        for i, plans in groupby(sequence(seed), key=lambda r: r["round"]):
            for plan in plans:
                profile, task = plan["profile"], plan["task"]
                args = samples[task, plan["n"], plan["order"]]
                ns, peak = [0, 0], [0, 0]
                for side in (plan["flip"], 1-plan["flip"]):
                    exe, _ = apps[profile, task, plan["ab"[side]]]
                    ns[side], peak[side] = timed.invoke(exe, *args)
                writer.writerow(dict(plan, ns_a=ns[0], ns_b=ns[1], peak_a=peak[0], peak_b=peak[1]))
            out.flush()
            os.fsync(out.fileno())
            print("completed round", i+1, "of", ROUNDS, flush=True)


def collect(root, seed, san):
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        if san:
            os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
            items = dict(build(tmp, True))
            print("instrumented", len(items), "checks", len(items)*len(list(timed.probes(TASKS[0]))))
            return
        env = setup(seed)
        env.update(driver=fingerprint(timed.DRIVER.read_bytes()), abi=fingerprint(timed.HEADER.read_bytes()),
                   profiles=list(PROFILES), foreign=timed.foreign_flags())
        for tool in ("zig", "blood", "clang++", "gcc"):
            cmd = [tool, "version" if tool == "zig" else "--version"]
            env["versions"][tool] = sp.check_output(cmd, text=True).splitlines()[0]
        root.mkdir()
        (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")
        samples, rows = {}, []
        for key, reps, xs in inputs(seed):
            task, n, order = key
            raw, result = samples[key] = timed.packet(task, xs, reps)
            rows.append(dict(task=task, n=n, order=order, reps=reps,
                             data=fingerprint(raw), output=fingerprint(result)))
        write(root/"inputs.csv", rows)
        apps = dict(build(tmp, False))
        write(root/"builds.csv", [row for _, row in apps.values()])
        verify_builds(root)
        print("checked", len(apps), "applications", flush=True)
        measure(root, seed, apps, samples)


def replay(root, seed, price=None):
    env = json.loads((root/"env.json").read_text())
    verify(env, seed)
    assert env["profiles"] == list(PROFILES)
    assert env["driver"] == fingerprint(timed.DRIVER.read_bytes())
    assert env["abi"] == fingerprint(timed.HEADER.read_bytes())
    assert env["foreign"] == timed.foreign_flags()
    verify_inputs(root, seed)
    builds = verify_builds(root, price)
    groups, peaks = {}, {}
    with (root/"timing.csv").open(newline="") as f:
        for row, plan in zip(csv.DictReader(f), sequence(seed), strict=True):
            key = tuple(plan[k] for k in ("profile", "task", "n", "order", "a", "b"))
            groups.setdefault(key, []).append(check_row(row, plan))
            for side in "ab":
                k = plan["profile"], plan["task"], plan[side]
                val = int(row["peak_"+side])
                assert val > 0
                peaks[k] = max(peaks.get(k, 0), val)
    assert all(len(v) == ROUNDS for v in groups.values()) and peaks.keys() == builds.keys()
    return groups, builds, peaks


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.sanitize and (args.new or args.second)):
        parser.error("keep assertions, run --sanitize separately")
    seed = SEEDS[args.second]
    root = args.new or ROOT / ("short2" if args.second else "short1")
    if args.new or args.sanitize:
        collect(root, seed, args.sanitize)
    if not args.sanitize:
        groups, builds, peaks = replay(root, seed)
        print("groups", len(groups), "builds", len(builds), "peak KiB", max(peaks.values()))
