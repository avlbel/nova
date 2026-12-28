"""Direct comparisons on mixed decimal spellings. Read-only replay by default."""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import compare
import ir01
import native
from cases import TASKS, digest, save

CC = ("gcc", "clang")
TOOLS = (*CC, "size", "ld")
MODES = ("c", "base", "value")
PAIRS = (("base", "base"), ("value", "base"), ("value", "c"), ("c", "c"))
SEEDS = (201771, 201772)
ROUNDS = 32
FLAGS = ["-std=c11", *native.FLAGS]
TABLES = ("inputs", "builds", "timing")
PHASES = ("object", "driver", "link")


def sources():
    apps = {}
    for task, canonical in compare.sources().items():
        apps[task, "c"] = native.foreign.source(task, "c")
        apps[task, "base"] = apps[task, "value"] = compare.padded(canonical)
    return apps


def generate(source, mode):
    if mode == "c":
        return source, ""
    with compare.compiler(mode):
        comp, _ = ir01.optimize(source, compact=True, library=True, digits=True)
        code = comp.build(library=True)
        trace = comp.trace["work"]["digits"]
        return code, trace["variant"] if trace["applied"] else trace["reason"]


def identity(task, mode, source, code, decision):
    assert decision == {"c": "", "base": "same radix", "value": "window"}[mode]
    unit = code if mode == "c" else code + native.bridge(task)
    return dict(task=task, mode=mode, decision=decision, source=digest(source),
                emitted=digest(code), c_bytes=len(code.encode()), unit=digest(unit))


def expected_builds(apps):
    expected = {}
    for (task, mode), source in apps.items():
        code, decision = generate(source, mode)
        if mode == "value":
            assert (code, decision) == generate(compare.sources()[task], "base")
        expected[task, mode] = identity(task, mode, source, code, decision)
    return expected


def flags(cc, san):
    opts = FLAGS.copy()
    if san:
        opts += [flag for flag in native.SAN if flag != "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            opts += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    return opts


def text_size(path):
    report = sp.check_output(["size", "-A", "-d", path], text=True)
    total = sum(int(cols[1]) for row in report.splitlines() if (cols := row.split())
                and (cols[0] == ".text" or cols[0].startswith(".text.")))
    assert total > 0
    return total


def build(folder, cc, task, mode, source, probes, *, san, timed):
    """First answer uses one checked random input, no driver timer, blocking waits."""
    assert not (san and timed)
    folder.mkdir()
    cmd = [cc, *flags(cc, san)]
    spans = {}

    def run(phase, *args):
        if timed:
            cpu = native.cpu_time()
            begin = perf_counter_ns()
        sp.run([*cmd, *args], cwd=folder, check=True)
        if timed:
            spans[phase+"_ns"] = perf_counter_ns()-begin
            spans[phase+"_cpu_ns"] = native.cpu_time()-cpu

    if timed:
        start = perf_counter_ns()
    code, decision = generate(source, mode)
    if timed:
        spans["emit_ns"] = 0 if mode == "c" else perf_counter_ns()-start
    unit = code if mode == "c" else code + native.bridge(task)
    (folder/"work.c").write_text(unit)
    run("object", "-c", "work.c", "-o", "work.o")
    run("driver", f"-DWIDTH={len(native.FIELDS[task])}", "-c", native.DRIVER, "-o", "driver.o")
    run("link", "driver.o", "work.o", *(["-no-pie"] if san else []), "-o", "app")
    exe, obj = folder/"app", folder/"work.o"
    if timed:
        spans["build_ns"] = perf_counter_ns()-start
    # native.checks ends with random, grouped. Both packets request a single call.
    first = sp.run([exe], input=probes[-2], capture_output=True, check=True)
    assert not first.stderr and first.stdout == bytes(16), first.stderr[:500]
    if timed:
        spans["first_ns"] = perf_counter_ns()-start
    for raw in probes[:-2] + probes[-1:]:
        native.invoke(exe, raw, timed=False)
    row = identity(task, mode, source, code, decision)
    if timed:
        row.update(spans, object_size=obj.stat().st_size, object_text=text_size(obj),
                   object_hash=digest(obj.read_bytes()), size=exe.stat().st_size,
                   text=text_size(exe), binary=digest(exe.read_bytes()))
    return dict(cc=cc, **row)


def schedule(seed):
    assert seed in SEEDS
    rng = Random(seed)
    cells = list(product(CC, TASKS, native.ORDERS, PAIRS))
    flips = {}
    for key in cells:
        choices = [0, 1]*(ROUNDS//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(cells)
        for pos, key in enumerate(cells):
            cc, task, order, (app, ref) = key
            yield dict(round=i, position=pos, cc=cc, task=task, order=order,
                       app=app, ref=ref, flip=flips[key][i])


def measure(tmp, samples, seed):
    rows = []
    for plan in schedule(seed):
        cc, task = plan["cc"], plan["task"]
        raw = samples[task, plan["order"]][0]
        times, peaks = {}, {}
        for role in (("app", "ref") if plan["flip"] else ("ref", "app")):
            exe = tmp/f"{cc}_{task}_{plan[role]}"/"app"
            times[role], peaks[role] = native.invoke(exe, raw, timed=True)
        rows.append(dict(**plan, ns_app=times["app"], ns_ref=times["ref"],
                         peak_app=peaks["app"], peak_ref=peaks["ref"]))
    return rows


def environment():
    versions = {tool: sp.check_output([tool, "--version"], text=True).splitlines()[0]
                for tool in TOOLS}
    host = dict(os=platform.platform(), python=platform.python_version(), versions=versions)
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith(("model name", "flags")):
            key, value = line.split(":", 1)
            host.setdefault(key.strip(), value.strip())
    return host


def metadata(seed):
    return dict(seed=seed, cpu=0, flags=FLAGS, rounds=ROUNDS, reps=native.REPS, n=native.N,
                driver=digest(native.DRIVER.read_bytes()),
                bridge={t: digest(native.bridge(t)) for t in TASKS})


def collect(target, seed, *, san=False):
    """Without a target, run probes only, with the caller's affinity."""
    timed = target is not None
    if timed:
        assert not san
        target.mkdir()
        os.sched_setaffinity(0, {0})
        assert os.sched_getaffinity(0) == {0}
        machine = environment()
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    samples = native.inputs(seed)
    probes = {t: list(native.checks(t, samples)) for t in TASKS}
    for t, packets in probes.items():
        raw = samples[t, "random"][0]
        assert len(packets) == 11 and packets[-2] == raw[:8] + bytes(8) + raw[16:]
    apps = sources()
    expected = expected_builds(apps)
    with TemporaryDirectory() as work:
        tmp = Path(work)
        rows = []
        for cc, task, mode in product(CC, TASKS, MODES):
            key = task, mode
            row = build(tmp/f"{cc}_{task}_{mode}", cc, task, mode, apps[key], probes[task],
                        san=san, timed=timed)
            assert all(row[k] == v for k, v in expected[key].items())
            rows.append(row)
        print(seed, "checked", len(rows), "builds", len(rows)*11, "probes", flush=True)
        if timed:
            native.write(target/"inputs.csv", [r for _, r in samples.values()])
            native.write(target/"builds.csv", rows)
            native.write(target/"timing.csv", measure(tmp, samples, seed))
            hashes = {s: digest((target/f"{s}.csv").read_bytes()) for s in TABLES}
            save(target/"env.json", dict(**metadata(seed), machine=machine, hashes=hashes))


def replay(folder, seed, *, verbose=False):
    """Rebuild the plan, input packets and emitted code in Python. Never invoke native tools."""
    env = json.loads((folder/"env.json").read_text())
    machine, hashes = env.pop("machine"), env.pop("hashes")
    assert set(machine) == {"os", "python", "versions", "model name", "flags"}
    assert set(machine["versions"]) == set(TOOLS)
    assert all(machine.values()) and all(machine["versions"].values())
    assert env == metadata(seed)
    assert hashes == {s: digest((folder/f"{s}.csv").read_bytes()) for s in TABLES}
    inputs = [{k: str(v) for k, v in row.items()} for _, row in native.inputs(seed).values()]
    assert native.read(folder/"inputs.csv") == inputs
    expected = expected_builds(sources())
    builds = {}
    for key, row in zip(product(CC, TASKS, MODES), native.read(folder/"builds.csv"), strict=True):
        cc, task, mode = key
        assert row["cc"] == cc and all(row[k] == str(v)
                                       for k, v in expected[task, mode].items())
        for field in ("binary", "object_hash"):
            assert len(row[field]) == 64 and len(bytes.fromhex(row[field])) == 32
        assert 0 < int(row["object_text"]) <= int(row["object_size"])
        assert 0 < int(row["text"]) <= int(row["size"])
        assert all(int(row[phase+suffix]) > 0 for phase in PHASES for suffix in ("_ns", "_cpu_ns"))
        emit = int(row["emit_ns"])
        assert (emit == 0 if mode == "c" else emit > 0)
        cost = sum(int(row[phase+"_ns"]) for phase in PHASES)
        assert emit+cost <= int(row["build_ns"]) < int(row["first_ns"])
        builds[key] = row
        if verbose:
            print("build", seed, *key, "bytes", *(row[k] for k in (
                "c_bytes", "object_size", "object_text", "size", "text")),
                "ms", *(f'{int(row[k+"_ns"])/1e6:.3f}'
                        for k in ("emit", *PHASES, "build", "first")))
    cells = {}
    for plan, row in zip(schedule(seed), native.read(folder/"timing.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        key = tuple(row[k] for k in ("cc", "task", "order", "app", "ref"))
        app, ref, p, q = (int(row[k]) for k in ("ns_app", "ns_ref", "peak_app", "peak_ref"))
        assert min(app, ref, p, q) > 0
        cells.setdefault(key, []).append((app/ref, plan["flip"], app, ref, p, q))
    stats = {}
    for key, values in sorted(cells.items()):
        rates, flips, apps, refs, peaks, ref_peaks = zip(*values)
        assert len(values) == ROUNDS and sum(flips) == ROUNDS//2
        q1, mid, q3 = quantiles(rates, method="inclusive")
        stats[key] = mid, max(peaks), max(ref_peaks)
        if verbose:
            sides = [median(r for r, flip, *_ in values if flip == f) for f in (0, 1)]
            warn = key[3] == key[4] and not .95 <= mid <= 1.05
            print("cell", seed, *key, "us", *(f"{median(x)/native.REPS/1000:.3f}"
                                            for x in (apps, refs)),
                  "quartiles", *(f"{r:.5f}" for r in (q1, mid, q3)),
                  "AB BA", *(f"{r:.5f}" for r in sides),
                  "KiB", max(peaks), max(ref_peaks), *(["noise"] if warn else []))
    return machine, builds, stats


def results(first, repeat):
    runs = [replay(folder, seed, verbose=True)
            for folder, seed in zip((first, repeat), SEEDS, strict=True)]
    assert runs[0][0] == runs[1][0]
    for key, row in runs[0][1].items():
        other = runs[1][1][key]
        for field in ("source", "emitted", "unit", "binary", "object_hash", "text",
                      "object_text", "size", "object_size"):
            assert row[field] == other[field], (key, field)
    for cc, task in product(CC, TASKS):
        cells = [stats for _, _, stats in runs]
        print("summary", cc, task)
        for app, ref in PAIRS:
            group = [s[cc, task, order, app, ref] for s in cells for order in native.ORDERS]
            ratios, peaks, refs = zip(*group)
            print(f"{app}/{ref}", *(f"{r:.5f}" for r in ratios), "KiB", max(peaks), max(refs),
                  "worst", f"{max(ratios):.5f}")


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--first", type=Path, default=compare.ROOT/"first")
    parser.add_argument("--repeat", type=Path, default=compare.ROOT/"repeat")
    args = parser.parse_args()
    if not __debug__ or (args.second and not args.new):
        parser.error("keep assertions, use --second with --new")
    if args.new:
        if args.new.exists():
            parser.error("need a fresh directory")
        seed = SEEDS[args.second]
        collect(args.new, seed)
        replay(args.new, seed, verbose=True)
    elif args.verify or args.sanitize:
        for seed in SEEDS:
            collect(None, seed, san=args.sanitize)
    else:
        results(args.first, args.repeat)


if __name__ == "__main__":
    main()
