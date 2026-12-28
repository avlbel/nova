"""Price generation and compilation of eight libraries. Only --new runs tools."""
import argparse
from fractions import Fraction
import gc
import json
import os
from pathlib import Path
from random import Random
import re
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import NamedTuple

import timing as t

SEEDS = (201734, 201735)
ROUNDS, COPIES = 16, 4
PHASES = ("generate", *t.CC)
FLAGS = [*t.FLAGS, "-std=c11", "-c"]
MODULES = range(8)
MODES = {"E": ("opt", "safe", "carry", "peel", "reload"), "R": ("opt", "safe", "carry")}
KEYS = [(task, mode, phase) for task in t.TASKS for mode in MODES[task] for phase in PHASES]
LIMIT = Fraction(11, 10)


class Series(NamedTuple):
    machine: dict
    builds: dict  # (task, mode, phase) -> eight module records
    pairs: dict   # same key -> 16 pairs in logical order (opt, mode)


def programs():
    apps = t.matrix("clang")
    return {task: apps[task, "opt"] for task in t.TASKS}


def schedule(seed):
    rng = Random(seed)
    keys = KEYS.copy()
    flips = {}
    for key in keys:
        side = [0, 1]*(ROUNDS//2)
        rng.shuffle(side)
        flips[key] = side
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, (task, mode, phase) in enumerate(keys):
            yield dict(round=i, position=j, task=task, mode=mode, phase=phase,
                       flip=flips[task, mode, phase][i])


def metadata(seed):
    return dict(seed=seed, rounds=ROUNDS, copies=COPIES, cpu=0, flags=FLAGS,
                programs=t.digest(t.native.PROGRAMS.read_bytes()), bridge=t.digest(t.native.BRIDGE))


def environment():
    machine = t.environment("clang")  # Clang and size only. No external language toolchains.
    machine["versions"]["gcc"] = sp.check_output(["gcc", "--version"], text=True).splitlines()[0]
    return machine


def validate(machine):
    versions = machine["versions"]
    assert set(versions) == {*t.CC, "size"}
    assert set(machine) == {"os", "python", "model name", "flags", "versions"}
    for value in [machine[k] for k in machine if k != "versions"] + list(versions.values()):
        assert isinstance(value, str) and value and not re.search(r"(^|\s|=)/", value)


def generate(task, mode, source):
    return tuple(t.unit(None, task, mode, i, s) for i, s in enumerate(source))


def measure(tmp, task, mode, phase, source, units):
    if phase == "generate":
        start = perf_counter_ns()
        batches = [generate(task, mode, source) for _ in range(COPIES)]
        ns = perf_counter_ns() - start
        assert all(batch == units for batch in batches)
        return ns, tuple(code.encode() for code in units)

    commands = []
    objects = []
    for i in MODULES:
        src, obj = f"lib{i}.c", f"lib{i}.o"
        (tmp/src).write_text(units[i], encoding="utf-8")
        (tmp/obj).unlink(missing_ok=True)
        commands.append([phase, *FLAGS, src, "-o", obj])
        objects.append(tmp/obj)
    start = perf_counter_ns()
    for cmd in commands:
        sp.run(cmd, check=True, cwd=tmp)  # blocking wait
    ns = perf_counter_ns() - start
    return ns, tuple(path.read_bytes() for path in objects)


def collect(folder, seed):
    if not __debug__ or not gc.isenabled():
        raise RuntimeError("keep assertions and automatic GC enabled")
    folder.mkdir()
    os.sched_setaffinity(0, {0})
    machine = environment()
    validate(machine)
    sources = programs()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        units = {(task, mode): generate(task, mode, sources[task])
                 for task in t.TASKS for mode in MODES[task]}
        builds, rows, artifacts = [], [], {}
        for task, mode, phase in KEYS:
            source, code = sources[task], units[task, mode]
            _, data = measure(tmp, task, mode, phase, source, code)
            artifacts[task, mode, phase] = data
            for i, payload in zip(MODULES, data, strict=True):
                text = 0 if phase == "generate" else t.text_bytes(tmp, [f"lib{i}.o"])
                origin = source[i] if phase == "generate" else code[i]
                builds.append(dict(task=task, mode=mode, phase=phase, module=i, size=len(payload),
                                   text=text, source=t.digest(origin), digest=t.digest(payload)))
        print(seed, "warmed", len(artifacts), "configurations", flush=True)

        for plan in schedule(seed):
            task, phase, flip = plan["task"], plan["phase"], plan["flip"]
            times = [0, 0]
            for side in (flip, 1-flip):
                mode = plan["mode"] if side else "opt"
                times[side], data = measure(tmp, task, mode, phase, sources[task], units[task, mode])
                assert data == artifacts[task, mode, phase], (plan, side)
            rows.append(dict(**plan, ns_opt=times[0], ns_mode=times[1]))

    hashes = {}
    for name, records in (("builds.csv", builds), ("timing.csv", rows)):
        t.native.write(folder/name, records)
        hashes[name] = t.digest((folder/name).read_bytes())
    with (folder/"env.json").open("x") as dest:
        print(json.dumps(dict(**metadata(seed), machine=machine, hashes=hashes), indent=2), file=dest)


def replay(folder, seed):
    if not __debug__:
        raise RuntimeError("keep assertions enabled")
    env = json.loads((folder/"env.json").read_text())
    machine, hashes = env.pop("machine"), env.pop("hashes")
    validate(machine)
    assert env == metadata(seed)
    assert hashes == {name: t.digest((folder/name).read_bytes()) for name in ("builds.csv", "timing.csv")}
    sources = programs()
    builds, pairs = {}, {}
    records = iter(t.native.read(folder/"builds.csv"))
    for task, mode, phase in KEYS:
        modules = builds[task, mode, phase] = []
        if phase == "generate":
            code = generate(task, mode, sources[task])
        for i in MODULES:
            row = next(records)
            assert (row["task"], row["mode"], row["phase"], row["module"]) == (task, mode, phase, str(i))
            row["size"], row["text"] = int(row["size"]), int(row["text"])
            assert re.fullmatch("[0-9a-f]{64}", row["digest"])
            if phase == "generate":
                assert row["source"] == t.digest(sources[task][i])
                assert row["size"] == len(code[i].encode()) and row["text"] == 0
                assert row["digest"] == t.digest(code[i])
            else:
                assert row["source"] == builds[task, mode, "generate"][i]["digest"]
                assert 0 < row["text"] < row["size"]
            modules.append(row)
    assert next(records, None) is None
    for row, plan in zip(t.native.read(folder/"timing.csv"), schedule(seed), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        pair = int(row["ns_opt"]), int(row["ns_mode"])
        assert min(pair) > 0
        pairs.setdefault((row["task"], row["mode"], row["phase"]), []).append(pair)
    return Series(machine, builds, pairs)


def check_timing(series, runtime):
    for cc in t.CC:
        host = runtime.machine[cc]
        assert t.same_host(host, series.machine)
        for tool in (cc, "size"):
            assert host["versions"][tool] == series.machine["versions"][tool]
    for (task, mode, phase), modules in series.builds.items():
        if phase in t.CC:
            text = sum(m["text"] for m in modules)
            assert text == runtime.builds[phase, task, mode]["lib_text"], (phase, task, mode, text)


def ratio(pairs):
    return median(Fraction(b, a) for a, b in pairs)


def limits(series, task, mode, phase):
    control = ratio(series.pairs[task, "opt", phase])
    flags = []
    if not Fraction(9, 10) <= control <= LIMIT:
        flags.append("noise")
    elif mode != "opt" and ratio(series.pairs[task, mode, phase]) > LIMIT:
        flags.append("time")
    a, b = [sum(row["size"] for row in series.builds[task, m, phase]) for m in ("opt", mode)]
    if phase in t.CC and Fraction(b, a) > LIMIT:
        flags.append("size")
    return a, b, flags


def report(series, seed):
    print("seed", seed)
    print("task mode phase ms_opt ms_mode median_ratio bytes_opt bytes_mode size_ratio limits")
    for task, mode, phase in KEYS:
        pairs = series.pairs[task, mode, phase]
        scale = (COPIES if phase == "generate" else 1)*1e6
        a, b, flags = limits(series, task, mode, phase)
        print(task, mode, phase, *(f"{median(col)/scale:.4f}" for col in zip(*pairs)),
              f"{float(ratio(pairs)):.5f}", a, b, f"{b/a:.5f}", ",".join(flags) or "-")


def both(root, timings=None):
    first = replay(root/"cost1", SEEDS[0])
    second = replay(root/"cost2", SEEDS[1])
    assert first.machine == second.machine and first.builds == second.builds
    for i, series in enumerate((first, second)):
        if timings:
            runtime = t.replay(timings/("repeat" if i else "first"), bool(i))
            check_timing(series, runtime)
        report(series, SEEDS[i])
    for task in t.TASKS:
        for mode in MODES[task][1:]:
            issues = [f"{i}/{phase}/{flag}" for i, series in enumerate((first, second), 1)
                      for phase in PHASES for flag in limits(series, task, mode, phase)[2]]
            print("cost", task, mode, *issues or ["pass"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    p.add_argument("--second", action="store_true")
    p.add_argument("--costs", type=Path, help="directory containing cost1 and cost2")
    p.add_argument("--check-timing", nargs="?", const=t.HERE, type=Path,
                   help="also check first and repeat in the given directory")
    args = p.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and (args.costs or args.check_timing)):
        p.error("keep assertions, use --new [--second] or replay [--costs DIR] [--check-timing [DIR]]")
    if args.new:
        seed = SEEDS[args.second]
        collect(args.new, seed)
        report(replay(args.new, seed), seed)
    else:
        both(args.costs or t.HERE, args.check_timing)
