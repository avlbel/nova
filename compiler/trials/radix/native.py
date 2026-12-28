"""Measure every distinct correct final source. Replay never runs a compiler."""
import argparse
from array import array
from itertools import chain
import json
import os
from pathlib import Path
import platform
from random import Random
import resource
from statistics import median, quantiles
from struct import pack, unpack
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

from cases import ROOT, TASKS, canonical, digest, save, stamp
import foreign

sys.path.insert(0, str(ROOT.parents[1]))
from versus_c.calls.measure import read, write
from judge import expected

NOVA = ("opt", "digits")
PILOT, SEEDS = 201751, (201752, 201753)
SERIES = ("first", "repeat")
ORDERS = ("random", "grouped")
N, REPS = 131072, 32
FLAGS = ["-O3", "-march=native"]
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
PROGRAMS = ROOT / "programs.json"
DRIVER = ROOT / "driver.c"
FIELDS = {"S": ("shift", "net"), "T": ("start", "end", "fuel", "pay")}

BRIDGE = """
#include <stddef.h>
void solve(const void *words, size_t n, int64_t *out) {
    S_Entry *rows = (S_Entry *)words;
    NStack stack = {rows, n, 1, n};
    Array_0_Entry a = {{&stack, 0, 1}, n, rows};
    S_Stats v = fn_work(&a);
    if (a.len != n || a.data != rows || a.frame.stack != &stack ||
        a.frame.mark || a.frame.level != 1 || stack.data != rows ||
        stack.top != n || stack.capacity != n || stack.depth != 1) abort();
    out[0] = (int64_t)v.f_count;
    out[1] = v.f_h1;
    out[2] = v.f_l1;
    out[3] = HIGH;
    out[4] = LOW;
}
"""


def bridge(task):
    body = BRIDGE.replace("HIGH", "0" if task == "S" else "v.f_h2")
    fields = FIELDS[task]
    body = body.replace("LOW", "0" if task == "S" else "v.f_l2")
    body += f'_Static_assert(sizeof(S_Entry) == {4*len(fields)}, "size");\n'
    for i, field in enumerate(fields):
        body += f'_Static_assert(offsetof(S_Entry, f_{field}) == {4*i}, "offset");\n'
    return body


def matrix(programs=PROGRAMS, *, pilot=False):
    data = ({t: [canonical(t)] for t in TASKS} if pilot else json.loads(programs.read_text()))
    assert set(data) == set(TASKS)
    apps = {}
    for task in TASKS:
        for mode in (("c",) if pilot else foreign.MODES):
            apps[mode, task, 0] = foreign.source(task, mode)
        texts = data[task]
        assert isinstance(texts, list) and len(set(texts)) == len(texts)
        for i, text in enumerate(texts):
            assert isinstance(text, str) and text
            for mode in NOVA:
                apps[mode, task, i] = text
    return apps


def name(key):
    mode, task, idx = key
    return f"{mode}_{task}_{idx}"


def records(task, events):
    """The flag on row i governs the transition to i+1, except on the last row."""
    shift, start, end = -10, -13, -10
    for hit, first, second in events:
        yield (shift, first) if task == "S" else (start, end, first, second)
        shift += hit
        start = end + (1 if hit else -(end & 1))  # misses include ties and overlaps
        end += 3


def packet(task, rows, reps=0):
    assert array("i").itemsize == 4 and sys.byteorder == "little"
    result = expected(task, rows)
    data = array("i", chain.from_iterable(rows))
    assert len(data) == len(rows) * len(FIELDS[task])
    return pack("<QQ5q", len(rows), reps, *result) + data.tobytes()


def inputs(seed):
    rng = Random(seed)
    hits = [1]*(N//2) + [0]*(N-1-N//2)
    rng.shuffle(hits)
    events = [(hit, rng.getrandbits(32)-2**31, rng.getrandbits(32)-2**31) for hit in hits]
    grouped = sorted(events, key=lambda row: row[0])
    samples = {}
    for task in TASKS:
        for order, source in zip(ORDERS, (events, grouped), strict=True):
            rows = list(records(task, chain(source, [(0, -17, 91)])))
            raw = packet(task, rows, REPS)
            count, h1, l1, h2, l2 = unpack("<5q", raw[16:56])
            assert len(rows) == N and count == N//2
            row = dict(task=task, order=order, n=N, count=count, h1=h1, l1=l1, h2=h2, l2=l2,
                       inputs=digest(raw[56:]), outputs=digest(raw[16:56]))
            samples[task, order] = raw, row
        assert samples[task, "random"][0][16:56] == samples[task, "grouped"][0][16:56]
    return samples


def checks(task, samples):
    lo, hi = -2**31, 2**31-1
    width = len(FIELDS[task])
    for xs in ([], [0], [hi], [lo, hi], [hi, lo, lo, hi, hi]):
        yield packet(task, [(x,)*width for x in xs])
    edge = [lo, hi, -524287, -1, 1, 262143, 1, 524287, 1, -262143, -1, lo, 0]
    for events in (
        [(1, x, y) for x, y in zip(edge, reversed(edge))],
        [(1, 7, -7)] + [(1, 1-2*(i%2), 2*(i%2)-1) for i in range(1, 4098)],
        [(int(i in (0, 73)), -1, 1) for i in range(8192)],
        [(0, hi, lo)]*4096,
    ):
        yield packet(task, list(records(task, events)))
    for order in ORDERS:
        raw = samples[task, order][0]
        yield raw[:8] + pack("<Q", 0) + raw[16:]


def rounds(seed):
    assert seed in (PILOT, *SEEDS)
    return 10 if seed == PILOT else 30


def schedule(apps, seed):
    rng = Random(seed)
    keys = [(key, order) for key in apps for order in ORDERS]
    flips = {}
    for key in keys:
        choices = [0, 1]*(rounds(seed)//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(rounds(seed)):
        rng.shuffle(keys)
        for j, (key, order) in enumerate(keys):
            yield key, dict(round=i, position=j, name=name(key), order=order,
                            flip=flips[key, order][i])


def invoke(exe, raw, *, timed):
    p = sp.run([exe], input=raw, capture_output=True, timeout=30)
    assert p.returncode == 0 and not p.stderr and len(p.stdout) == 16, (
        exe, p.returncode, p.stderr[:500], p.stdout[:48])
    ns, peak = unpack("<QQ", p.stdout)
    assert (ns > 0 and peak > 0) if timed else (ns == peak == 0)
    return ns, peak


def cpu_time():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime+usage.ru_stime)*1e9)


def build(folder, key, source, san):
    folder.mkdir()
    mode, task, idx = key
    flags = FLAGS + (SAN if san else [])

    def cc(*args):
        sp.run(["gcc", *flags, "-std=c11", *args], cwd=folder, check=True)

    if not san:
        cpu = cpu_time()
        start = perf_counter_ns()
    decision = ""
    if mode in NOVA:
        from ir01 import optimize

        comp, _ = optimize(source, compact=True, library=True, digits=mode == "digits")
        code = comp.build(library=True)
        if mode == "digits":
            trace = comp.trace["work"]["digits"]
            decision = "applied" if trace["applied"] else trace["reason"]
        (folder/"work.c").write_text(code + bridge(task))
        cc("-c", "work.c", "-o", "work.o")
        args = ["work.o"]
    else:
        args = foreign.build(folder, task, mode, flags, san)
    defines = ["-D"+mode.upper()] if mode in ("goose", "blood") else []
    cc(*defines, f"-DWIDTH={len(FIELDS[task])}", "-I.", "-c", DRIVER, "-o", "driver.o")
    cc("driver.o", *args, "-o", "app")
    if san:
        return
    elapsed = perf_counter_ns()-start
    cpu = cpu_time()-cpu
    exe = folder/"app"
    return dict(name=name(key), mode=mode, task=task, idx=idx, digits=decision,
                ns=elapsed, child_ns=cpu, size=exe.stat().st_size,
                source=digest(source), binary=digest(exe.read_bytes()))


def metadata(programs, seed):
    pilot = seed == PILOT
    sources = stamp({t: [canonical(t)] for t in TASKS}) if pilot else digest(programs.read_bytes())
    return dict(programs=sources, driver=digest(DRIVER.read_bytes()), seed=seed,
                bridge={t: digest(bridge(t)) for t in TASKS},
                foreign={} if pilot else json.loads(json.dumps(foreign.meta())),
                flags=FLAGS, rounds=rounds(seed), reps=REPS, cpu=0)


def environment(pilot):
    tools = ("gcc",) if pilot else ("gcc", "g++", "clang", "rustc", "goose", "zig", "blood")
    versions = {}
    for tool in tools:
        cmd = [tool, "version" if tool == "zig" else "--version"]
        versions[tool] = sp.check_output(cmd, text=True).splitlines()[0]
    env = dict(os=platform.platform(), python=platform.python_version(), versions=versions)
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith(("model name", "flags")):
            key, value = line.split(":", 1)
            env.setdefault(key.strip().replace("flags", "features"), value.strip())
    return env


def collect(target, seed, san, programs=PROGRAMS):
    os.sched_setaffinity(0, {0})
    pilot = seed == PILOT
    apps, samples = matrix(programs, pilot=pilot), inputs(seed)
    probes = {t: list(checks(t, samples)) for t in TASKS}
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        rows = []
        count = 0
        for key, source in apps.items():
            mode, task, _ = key
            if san and mode not in (*NOVA, *foreign.SANITIZABLE):
                continue
            folder = tmp/name(key)
            rows.append(build(folder, key, source, san))
            for raw in probes[task]:
                invoke(folder/"app", raw, timed=False)
                count += 1
        print("checked", len(rows), "builds", count, "probes", flush=True)
        if san:
            return
        env = environment(pilot)
        env.update(metadata(programs, seed))
        target.mkdir()
        write(target/"builds.csv", rows)
        write(target/"inputs.csv", [row for _, row in samples.values()])
        timings = []
        for key, plan in schedule(apps, seed):
            _, task, _ = key
            raw = samples[task, plan["order"]][0]
            times, peaks = [0, 0], [0, 0]
            for i in (plan["flip"], 1-plan["flip"]):
                exe = tmp/name(key if i else ("c", task, 0))/"app"
                times[i], peaks[i] = invoke(exe, raw, timed=True)
            timings.append(dict(**plan, ns_c=times[0], ns_app=times[1], peak_c=peaks[0], peak_app=peaks[1]))
        write(target/"timing.csv", timings)
        for stem in ("builds", "inputs", "timing"):
            env[stem] = digest((target/f"{stem}.csv").read_bytes())
        save(target/"env.json", env)


def replay(folder, seed, programs=PROGRAMS, *, verbose=False):
    """Check all records. Keys (mode, task, program index, order), values (ratio, peak KiB)."""
    env = json.loads((folder/"env.json").read_text())
    assert all(env[k] == v for k, v in metadata(programs, seed).items())
    for stem in ("builds", "inputs", "timing"):
        assert env[stem] == digest((folder/f"{stem}.csv").read_bytes())
    rows = [r for _, r in inputs(seed).values()]
    assert read(folder/"inputs.csv") == [{k: str(v) for k, v in r.items()} for r in rows]
    apps = matrix(programs, pilot=seed == PILOT)
    for (key, source), row in zip(apps.items(), read(folder/"builds.csv"), strict=True):
        assert (row["mode"], row["task"], int(row["idx"])) == key and row["name"] == name(key)
        assert bool(row["digits"]) == (key[0] == "digits")
        assert row["source"] == digest(source) and len(bytes.fromhex(row["binary"])) == 32
        assert min(int(row[k]) for k in ("ns", "child_ns", "size")) > 0
    groups = {}
    for (key, plan), row in zip(schedule(apps, seed), read(folder/"timing.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        c, app, p, q = (int(row[k]) for k in ("ns_c", "ns_app", "peak_c", "peak_app"))
        assert min(c, app, p, q) > 0
        groups.setdefault((*key, plan["order"]), []).append((app/c, q, plan["flip"], app))
    stats = {}
    for key, values in groups.items():
        assert len(values) == rounds(seed) and sum(r[2] for r in values) == rounds(seed)//2
        ratio, peak, _, ns = zip(*values)
        mid = median(ratio)
        stats[key] = mid, max(peak)
        if verbose:
            warn = key[0] == "c" and not .95 <= mid <= 1.05
            print("cell", seed, *key, "us", f"{median(ns)/REPS/1000:.3f}", "quartiles",
                  *(f"{v:.5f}" for v in quantiles(ratio, method="inclusive")),
                  "KiB", max(peak), *(["noise"] if warn else []))
    return stats


def results(programs=PROGRAMS, *, verbose=False):
    """Worst of four medians and peak KiB keyed by (mode, task, program index)."""
    runs = [replay(ROOT/f, seed, programs, verbose=verbose)
            for f, seed in zip(SERIES, SEEDS, strict=True)]
    answer = {}
    for key in matrix(programs):
        cells = [run[(*key, order)] for run in runs for order in ORDERS]
        answer[key] = tuple(map(max, zip(*cells)))
        if verbose:
            print(name(key), *(f"{r:.5f}" for r, _ in cells), answer[key][1])
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--sanitize", action="store_true")
    series = parser.add_mutually_exclusive_group()
    series.add_argument("--pilot", action="store_true")
    series.add_argument("--second", action="store_true")
    parser.add_argument("--programs", type=Path, default=PROGRAMS)
    args = parser.parse_args()
    if not __debug__ or (args.second and not args.new):
        parser.error("keep assertions, use --second with --new")
    if args.new and args.new.exists():
        parser.error("need a fresh directory")
    seed = PILOT if args.pilot else SEEDS[args.second]
    if args.new or args.sanitize:
        collect(args.new, seed, args.sanitize, args.programs)
    if args.new or (args.pilot and not args.sanitize):
        replay(args.new or ROOT/"pilot", seed, args.programs, verbose=True)
    elif not args.sanitize:
        results(args.programs, verbose=True)
