"""Measure complete correct eight-module packages with one C driver, no LTO."""
import argparse
from array import array
import json
import os
from pathlib import Path
from random import Random
import resource
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

from cases import ROOT, checked_kit, digest, expected
import foreign

sys.path.insert(0, str(ROOT.parents[1]))
from versus_c.calls.measure import environment, read, write

TASKS = ("E", "R")
NOVA = ("b4", "nova")
SEEDS = (201722, 201723)
SERIES = ("first", "repeat")
ORDERS = ("random", "grouped")
ROUNDS, REPS = 30, 128
FLAGS = ["-O3", "-march=native"]
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
PROGRAMS = ROOT / "programs.json"
DRIVER = ROOT / "driver.c"
MAX = 2**64-1

BRIDGE = """
size_t applyINDEX(size_t *xs, size_t *dst, size_t n, size_t m, size_t limit) {
    NStack src = {xs, n, 1, n}, out = {dst, m, 1, m};
    Array_0_usize a = {{&src, 0, 1}, n, xs}, b = {{&out, 0, 1}, m, dst};
    size_t r = fn_CALL(&a, &b, limit);
    if (a.len != n || b.len != m || a.data != xs || b.data != dst) abort();
    return r;
}
"""


def matrix(programs=PROGRAMS):
    data = json.loads(programs.read_text())
    assert set(data) == set(TASKS)
    apps = {}
    for task in TASKS:
        for mode in foreign.MODES:
            apps[mode, task, 0] = foreign.source(task, mode)
        texts = data[task]
        assert isinstance(texts, list) and len({tuple(s) for s in texts}) == len(texts)
        for i, sources in enumerate(texts):
            assert isinstance(sources, list) and len(sources) == 8
            assert all(isinstance(s, str) and s for s in sources)
            for mode in NOVA:
                apps[mode, task, i] = sources
    return apps


def name(key):
    mode, task, idx = key
    return f"{mode}_{task}_{idx}"


def packet(task, xs, m, limit, reps=0):
    assert array("Q").itemsize == 8 and sys.byteorder == "little"
    raw = array("Q", [len(xs), m, limit, reps, *xs])
    outputs = array("Q")
    for i in range(8):
        result = expected(task, i, xs, m, limit)
        assert len(result) == min(m, len(xs))
        outputs.extend(result)
        outputs.extend([MAX]*(m-len(result)))
    return raw.tobytes(), outputs.tobytes()


def inputs(seed):
    xs = list(range(256))*16
    Random(seed).shuffle(xs)
    samples = {}
    for task in TASKS:
        for order, words in zip(ORDERS, (xs, sorted(xs)), strict=True):
            raw, result = packet(task, words, 4096, 128, REPS)
            row = dict(task=task, order=order, count=4096, limit=128,
                       inputs=digest(raw), outputs=digest(result))
            samples[task, order] = raw, result, row
    return samples


def schedule(apps, seed):
    rng = Random(seed)
    keys = [(key, order) for key in apps for order in ORDERS]
    flips = {}
    for key in keys:
        choices = [0, 1]*(ROUNDS//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, (key, order) in enumerate(keys):
            yield key, dict(round=i, position=j, name=name(key), order=order,
                            flip=flips[key, order][i])


def invoke(exe, raw, expected_bytes, *, timed):
    p = sp.run([exe], input=raw, capture_output=True, timeout=30)
    assert p.returncode == 0 and not p.stderr and len(p.stdout) >= 16 and p.stdout[16:] == expected_bytes, (
        exe, p.returncode, p.stderr[:300], p.stdout[:48], expected_bytes[:32])
    ns, peak = array("Q", p.stdout[:16])
    assert (ns > 0 and peak > 0) if timed else (ns == peak == 0)
    return ns, peak


def checks(task, samples):
    edge = [0, 1, 2, MAX, MAX-1, 2**32-1, 2**32, 127, 128, 129, 128, 127]
    for xs in ([], [0], [MAX], [2, 1], edge):
        for m in sorted({0, 1, len(xs), max(0, len(xs)-1), len(xs)+2}):
            for limit in (0, 2, 128, MAX):
                yield packet(task, xs, m, limit)
    for order in ORDERS:
        raw, result, _ = samples[task, order]
        header = array("Q", raw)
        header[3] = 0
        yield header.tobytes(), result


def source_hash(source):
    return digest(json.dumps(source, ensure_ascii=False, separators=(",", ":")))


def cpu_time():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime+usage.ru_stime)*1e9)


def build(kit, folder, key, source, san):
    from judge import generate

    folder.mkdir()
    mode, task, _ = key
    flags = FLAGS + (SAN if san else [])

    def cc(*args):
        sp.run(["gcc", *flags, "-std=c11", *args], cwd=folder, check=True)

    if not san:
        cpu = cpu_time()
        start = perf_counter_ns()
    if mode in NOVA:
        args = []
        prefix = {"E": "edge", "R": "run"}[task]
        for i, text in enumerate(source):
            code = generate(kit, mode, text)
            assert code
            bridge = BRIDGE.replace("INDEX", str(i)).replace("CALL", prefix+str(i))
            (folder/f"lib{i}.c").write_text(code+bridge)
            cc("-c", f"lib{i}.c", "-o", f"lib{i}.o")
            args.append(f"lib{i}.o")
    else:
        args = foreign.build(folder, task, mode, flags, san)
    defines = ["-D"+mode.upper()] if mode in ("goose", "blood") else []
    cc(*defines, "-I.", "-c", DRIVER, "-o", "driver.o")
    cc("driver.o", *args, "-o", "app")
    if san:
        return
    elapsed = perf_counter_ns()-start
    cpu = cpu_time()-cpu
    exe = folder/"app"
    return dict(name=name(key), mode=mode, task=task, idx=key[2], ns=elapsed, child_ns=cpu,
                size=exe.stat().st_size, source=source_hash(source),
                binary=digest(exe.read_bytes()))


def metadata(programs):
    return dict(programs=digest(programs.read_bytes()), driver=digest(DRIVER.read_bytes()),
                bridge=digest(BRIDGE), foreign=json.loads(json.dumps(foreign.meta())),
                flags=FLAGS, rounds=ROUNDS, reps=REPS, cpu=0)


def collect(kit, target, seed, san, programs=PROGRAMS):
    stamp = checked_kit(kit)
    os.sched_setaffinity(0, {0})
    apps, samples = matrix(programs), inputs(seed)
    probes = {t: list(checks(t, samples)) for t in TASKS}
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        rows = []
        count = 0
        for key, source in apps.items():
            mode, task, _ = key
            if san and mode not in (*NOVA, "c", "cpp", "goose"):
                continue
            folder = tmp/name(key)
            rows.append(build(kit, folder, key, source, san))
            for args in probes[task]:
                invoke(folder/"app", *args, timed=False)
                count += 1
        print("checked", len(rows), "builds", count, "probes", flush=True)
        if san:
            return
        env = environment(0)
        env.update(metadata(programs), seed=seed, kit=stamp)
        for tool in ("gcc", "zig", "blood"):
            cmd = [tool, "version" if tool == "zig" else "--version"]
            env["versions"][tool] = sp.check_output(cmd, text=True).splitlines()[0]
        target.mkdir()
        write(target/"builds.csv", rows)
        write(target/"inputs.csv", [r for _, _, r in samples.values()])
        timings = []
        for key, plan in schedule(apps, seed):
            _, task, _ = key
            xs, outputs, _ = samples[task, plan["order"]]
            times, peaks = [0, 0], [0, 0]
            for i in (plan["flip"], 1-plan["flip"]):
                exe = tmp/name(key if i else ("c", task, 0))/"app"
                times[i], peaks[i] = invoke(exe, xs, outputs, timed=True)
            timings.append(dict(**plan, ns_c=times[0], ns_app=times[1], peak_c=peaks[0], peak_app=peaks[1]))
        write(target/"timing.csv", timings)
        for stem in ("builds", "inputs", "timing"):
            env[stem] = digest((target/f"{stem}.csv").read_bytes())
        (target/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def replay(folder, seed, programs=PROGRAMS, *, verbose=False):
    """Check all records. Keys (mode, task, program index, order), values (ratio, peak KiB)."""
    env = json.loads((folder/"env.json").read_text())
    assert env["seed"] == seed and env["kit"] == json.loads((ROOT/"sealed.json").read_text())["kit"]
    assert all(env[k] == v for k, v in metadata(programs).items())
    for stem in ("builds", "inputs", "timing"):
        assert env[stem] == digest((folder/f"{stem}.csv").read_bytes())
    rows = [r for _, _, r in inputs(seed).values()]
    assert read(folder/"inputs.csv") == [{k: str(v) for k, v in r.items()} for r in rows]
    apps = matrix(programs)
    for (key, source), row in zip(apps.items(), read(folder/"builds.csv"), strict=True):
        assert (row["mode"], row["task"], int(row["idx"])) == key and row["name"] == name(key)
        assert row["source"] == source_hash(source) and len(bytes.fromhex(row["binary"])) == 32
        assert min(int(row[k]) for k in ("ns", "child_ns", "size")) > 0
    groups = {}
    for (key, plan), row in zip(schedule(apps, seed), read(folder/"timing.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        c, app, p, q = (int(row[k]) for k in ("ns_c", "ns_app", "peak_c", "peak_app"))
        assert min(c, app, p, q) > 0
        groups.setdefault((*key, plan["order"]), []).append((app/c, q, plan["flip"], app))
    stats = {}
    for key, values in groups.items():
        assert len(values) == ROUNDS and sum(r[2] for r in values) == ROUNDS//2
        ratio, peak, _, ns = zip(*values)
        stats[key] = median(ratio), max(peak)
        if verbose:
            print("cell", *key, "us", f"{median(ns)/REPS/1000:.3f}", "quartiles",
                  *(f"{v:.5f}" for v in quantiles(ratio, method="inclusive")), "KiB", max(peak))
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
            warn = key[0] == "c" and any(not .95 <= r <= 1.05 for r, _ in cells)
            print(name(key), *(f"{r:.5f}" for r, _ in cells), answer[key][1], *(["noise"] if warn else []))
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--programs", type=Path, default=PROGRAMS)
    args = parser.parse_args()
    if (not __debug__ or bool(args.kit) != bool(args.new or args.sanitize)
            or (args.sanitize and (args.new or args.second)) or (args.second and not args.new)):
        parser.error("keep assertions, use --kit with either --new or --sanitize")
    if args.new and args.new.exists():
        parser.error("need a fresh directory")
    if args.kit:
        seed = SEEDS[args.second]
        collect(args.kit.resolve(), args.new, seed, args.sanitize, args.programs)
        if args.new:
            replay(args.new, seed, args.programs, verbose=True)
    else:
        results(args.programs, verbose=True)
