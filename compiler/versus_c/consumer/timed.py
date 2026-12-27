"""Fresh processes, adjacent measurements, immutable inputs and archival replay."""
import argparse
from array import array
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import tempfile
from time import perf_counter_ns

from common import (ROOT, ROUNDS, PROFILES, TASKS, fingerprint, schedule, read, write,
                    sections, verify, setup, check_row)
from engine import NOVA, text, emit, model, manual
from check import bc
import foreign

SEEDS = (201713, 201714)
REPS = {0: 1048576, 1: 1048576, 30: 131072, 31: 131072, 32: 131072,
        33: 131072, 1024: 4096, 8191: 512}
EXTRA = (31, 1024, 8191)
SENTINEL = 0xA5A5A5A5A5A5A5A5
DRIVER = ROOT / "driver.c"
HEADER = ROOT.parent / "llvm01" / "array_abi.h"


def matrix():
    for profile in PROFILES:
        extra = profile.endswith(("-scalar", "-call"))
        for task in TASKS:
            modes = ("c", "base", "map")
            if not extra:
                if task != "branch":
                    modes += ("small", "width", "shape")
                modes += ("cpp", "goose")
                if profile == "gcc-haswell":
                    modes += ("rust", "safe", "fast", "blood")
            yield profile, task, modes


def sequence(seed):
    keys = []
    for profile, task, modes in matrix():
        basic = [("c", "c"), ("base", "base"), ("c", "base"), ("c", "map"), ("base", "map")]
        if "small" in modes:
            basic += [("c", "small"), ("small", "map")]
        for n in REPS:
            large = n in EXTRA
            extra = profile.endswith(("-scalar", "-call"))
            if extra and not large:
                continue
            for order in (("fresh", "sorted") if large and not extra else ("fresh",)):
                pairs = basic.copy()
                if large and order == "fresh":
                    pairs += [("base", m) for m in modes if m in ("width", "shape")]
                    pairs += [("c", m) for m in modes if m in foreign.MODES]
                for a, b in pairs:
                    keys.append((profile, task, n, order, a, b))
    for i, j, (profile, task, n, order, a, b), flip in schedule(keys, seed):
        yield dict(round=i, position=j, profile=profile, task=task, n=n, order=order, a=a, b=b, flip=flip)


def packet(task, xs, reps):
    ys = [SENTINEL] * len(xs)
    expected, src, dst = model(task, xs, ys, reps)
    warm = model(task, xs, ys, 5)[0]
    raw = array("Q", [len(xs), reps, *xs]).tobytes()
    result = array("Q", [warm, expected, *src, *dst]).tobytes()
    return raw, result


def samples(seed):
    rng = Random(seed)
    for n, reps in REPS.items():
        fresh = [rng.getrandbits(64) for _ in range(n)]
        for order, xs in (("fresh", fresh), ("sorted", sorted(fresh))):
            if order == "sorted" and n not in EXTRA:
                continue
            for task in TASKS:
                inputs = packet(task, xs, reps)
                row = dict(task=task, n=n, order=order, reps=reps,
                           data=fingerprint(inputs[0]), output=fingerprint(inputs[1]))
                yield (task, n, order), (inputs, row)


def invoke(exe, raw, expected):
    p = sp.run([exe], input=raw, capture_output=True, timeout=30)
    assert p.returncode == 0 and not p.stderr and p.stdout[16:] == expected, (
        exe, p.returncode, p.stderr[:240], p.stdout[:32], expected[:16])
    ns, peak = array("Q", p.stdout[:16])
    assert ns > 0 and peak > 0
    return ns, peak


def source(task, mode):
    if mode in NOVA:
        return text(task)
    if mode in foreign.MODES:
        return foreign.source(task, mode)
    return manual(task, mode)


def unit(task, mode):
    body = source(task, mode)
    return emit(body, mode) if mode in NOVA else body


def compile_one(folder, profile, task, mode, san):
    folder.mkdir()
    cc = profile.split("-")[0]
    checks = bc.cc_flags(cc, san)
    flags = PROFILES[profile]+[v for v in checks if v != "-no-pie"]
    start = perf_counter_ns()
    if mode in foreign.MODES:
        args = foreign.build(folder, task, mode, cc, flags, san)
    else:
        (folder/"work.c").write_text(unit(task, mode))
        sp.run([cc, *flags, "-std=c11", "-c", "work.c", "-o", "work.o"],
               check=True, timeout=30, cwd=folder)
        args = ["work.o"]
    defines = ["-DNOVA"] if mode in NOVA else ["-D"+mode.upper()] if mode in ("goose", "blood") else []
    sp.run([cc, "-O2", "-fPIE", *checks, "-std=c11", "-I", HEADER.parent, "-I", ".",
            *defines, DRIVER, *args, "-o", "app"], check=True, cwd=folder, timeout=30)
    elapsed = perf_counter_ns()-start
    exe = folder/"app"
    obj = folder/("work.a" if mode == "blood" else "work.o")
    return dict(profile=profile, task=task, mode=mode, source=fingerprint(source(task, mode)),
                unit=fingerprint(unit(task, mode)), obj=fingerprint(obj.read_bytes()),
                binary=fingerprint(exe.read_bytes()), bytes=exe.stat().st_size,
                text=sections(exe), build_ns=elapsed)


def probes(task):
    edge = [0, 1, 17, 112, 113, 65535, 65536, 2**32-1, 2**32, 2**63, 2**64-1]
    rng = Random(201710)
    for xs in ([], [0], [2**64-1], edge):
        for reps in (0, 1, 2, 33):
            yield packet(task, xs, reps)
    for n in (30, 31, 32, 33, 1024, 8191, 32768):
        yield packet(task, [rng.getrandbits(64) for _ in range(n)], 9)


def builds(tmp, san):
    sets = {task: list(probes(task)) for task in TASKS}
    for profile, task, modes in matrix():
        for mode in modes:
            if san and mode in ("rust", "safe", "fast", "blood"):
                continue
            if san and profile.endswith(("-call", "-scalar")):
                continue
            folder = tmp / f"{profile}-{task}-{mode}"
            row = compile_one(folder, profile, task, mode, san)
            for raw, expected in sets[task]:
                invoke(folder/"app", raw, expected)
            yield (profile, task, mode), (folder/"app", row)


def foreign_flags():
    return dict(rust=foreign.RUST_FLAGS, zig=foreign.ZIG_FLAGS, zig_modes=foreign.ZIG,
                blood=foreign.BLOOD_FLAGS, package=fingerprint(foreign.PACKAGE),
                adapters={m: fingerprint(v) for m, v in foreign.ADAPTERS.items()})


def collect(root, seed, san):
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        if san:
            os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
            items = dict(builds(tmp, True))
            print("instrumented", len(items), "checks", len(items)*len(list(probes(TASKS[0]))))
            return
        env = setup(seed)
        env.update(driver=fingerprint(DRIVER.read_bytes()), abi=fingerprint(HEADER.read_bytes()),
                   foreign=foreign_flags())
        for tool in ("zig", "blood", "clang++", "gcc"):
            env["versions"][tool] = sp.check_output([tool, "version" if tool == "zig" else "--version"], text=True).splitlines()[0]
        root.mkdir()
        (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")
        data = dict(samples(seed))
        write(root/"inputs.csv", [row for _, row in data.values()])
        apps = dict(builds(tmp, False))
        write(root/"builds.csv", [row for _, row in apps.values()])
        rows = []
        print("checked", len(apps), "applications", flush=True)
        for plan in sequence(seed):
            profile, task = plan["profile"], plan["task"]
            inputs, _ = data[task, plan["n"], plan["order"]]
            ns, peak = [0, 0], [0, 0]
            for i in (plan["flip"], 1-plan["flip"]):
                app, _ = apps[profile, task, plan["ab"[i]]]
                ns[i], peak[i] = invoke(app, *inputs)
            rows.append(dict(**plan, ns_a=ns[0], ns_b=ns[1], peak_a=peak[0], peak_b=peak[1]))
            if not plan["position"]:
                print("round", plan["round"], "pair", len(rows), flush=True)
        write(root/"timing.csv", rows)
        print("pairs", len(rows))


def replay(root, seed, price=None):
    env = json.loads((root/"env.json").read_text())
    verify(env, seed)
    assert env["driver"] == fingerprint(DRIVER.read_bytes())
    assert env["abi"] == fingerprint(HEADER.read_bytes())
    assert env["foreign"] == foreign_flags()
    inputs = [row for _, (_, row) in samples(seed)]
    assert read(root/"inputs.csv") == [{k: str(v) for k, v in row.items()} for row in inputs]
    keys = [(p, t, mode) for p, t, modes in matrix() for mode in modes]
    builds = {}
    for key, r in zip(keys, read(root/"builds.csv"), strict=True):
        profile, task, mode = key
        assert key == (r["profile"], r["task"], r["mode"])
        assert r["source"] == fingerprint(source(task, mode))
        assert r["unit"] == fingerprint(unit(task, mode))
        assert len(bytes.fromhex(r["binary"])) == len(bytes.fromhex(r["obj"])) == 32
        assert 0 < int(r["text"]) < int(r["bytes"]) and int(r["build_ns"]) > 0
        if task == "branch" and mode == "map":
            assert r["binary"] == builds[profile, task, "base"]["binary"]
        if price and mode in ("map", "base"):
            assert r["obj"] == price[task, mode, profile]["digest"]
        builds[key] = r
    rows = read(root/"timing.csv")
    groups, peaks = {}, {}
    for row, plan in zip(rows, sequence(seed), strict=True):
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
    root = args.new or ROOT / ("repeat" if args.second else "first")
    if args.new or args.sanitize:
        collect(root, seed, args.sanitize)
    if not args.sanitize:
        groups, builds, peaks = replay(root, seed)
        print("groups", len(groups), "builds", len(builds), "peak KiB", max(peaks.values()))
