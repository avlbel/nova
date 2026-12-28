"""One common driver. Price the main pairs and the direct prepared-C controls separately."""
import argparse
import json
import os
from pathlib import Path
from statistics import median, quantiles
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"versus_c/divflow"))
import kernels  # Configures the #355 models, exports and package ABI.
from kernels import native, digest

PROGRAMS = HERE/"programs.json"
SEEDS = (201811, 201812)
PREPARED = ("d78", "scaled")


def matrix(programs):
    apps = native.matrix(programs)
    for task in native.TASKS:
        for mode in PREPARED:
            apps[mode, task, 0] = kernels.source(task, mode)
    return apps


def references(mode):
    return ("c", *PREPARED) if mode == "b4" else ("c",)


def schedule(apps, seed):
    # The original scheduler balances each label independently per input order.
    labels = {}
    for key in apps:
        mode, task, index = key
        for base in references(mode):
            labels[mode+"."+base, task, index] = (base, task, 0), key
    for label, row in native.schedule(labels, seed):
        left, right = labels[label]
        row.update(name=native.name(right), reference=native.name(left))
        yield left, right, row


def build(kit, folder, key, src, san):
    mode, task, idx = key
    if mode not in PREPARED:
        return native.build(kit, folder, key, src, san)
    # divflow normally raises the repetition cap. Retain the exact #355 driver here.
    assert native.FLAGS == kernels.FLAGS and idx == 0
    with patch.object(kernels, "DRIVER", native.DRIVER.read_text()):
        row = kernels.build(kit, folder, "gcc", task, mode, san)
    assert row["source"] == row["generated"] == native.source_hash(src)
    del row["cc"], row["generated"]
    row.update(name=native.name(key), idx=idx)
    return row


def metadata(programs, seed):
    kit = json.loads((HERE/"sealed.json").read_text())["kit"]
    return dict(native.metadata(programs), seed=seed, kit=kit, prepared=list(PREPARED))


def collect(kit, target, seed, san, programs=PROGRAMS):
    meta = metadata(programs, seed)
    assert native.checked_kit(kit) == meta["kit"]
    os.sched_setaffinity(0, {0})
    apps, samples = matrix(programs), native.inputs(seed)
    probes = {t: list(native.checks(t, samples)) for t in native.TASKS}
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    with TemporaryDirectory() as work:
        root = Path(work)
        builds, count = [], 0
        for key, src in apps.items():
            mode, task, _ = key
            if san and mode not in (*native.NOVA, "c", "cpp", "goose", *PREPARED):
                continue
            folder = root/native.name(key)
            builds.append(build(kit, folder, key, src, san))
            if san:
                symbols = sp.check_output(["nm", folder/"app"], text=True)
                assert "__asan_report_load" in symbols and "__ubsan_handle_" in symbols
            for raw, out in probes[task]:
                native.invoke(folder/"app", raw, out, timed=False)
                count += 1
        print("checked", len(builds), "builds", count, "probes", flush=True)
        if san:
            return

        env = native.environment(0)
        env.update(meta)
        for tool in ("gcc", "zig", "blood"):
            cmd = [tool, "version" if tool == "zig" else "--version"]
            env["versions"][tool] = sp.check_output(cmd, text=True).splitlines()[0]
        target.mkdir()
        native.write(target/"builds.csv", builds)
        native.write(target/"inputs.csv", [r for _, _, r in samples.values()])
        timings = []
        for left, right, row in schedule(apps, seed):
            raw, out, _ = samples[right[1], row["order"]]
            times, peaks = [0, 0], [0, 0]
            for i in (row["flip"], 1-row["flip"]):
                exe = root/native.name((left, right)[i])/"app"
                times[i], peaks[i] = native.invoke(exe, raw, out, timed=True)
            timings.append(dict(row, ns_c=times[0], ns_app=times[1],
                                peak_c=peaks[0], peak_app=peaks[1]))
        native.write(target/"timing.csv", timings)
        for stem in ("builds", "inputs", "timing"):
            env[stem] = digest((target/(stem+".csv")).read_bytes())
        (target/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def replay(folder, seed, programs=PROGRAMS, *, verbose=False):
    """Key (mode, task, index, reference mode, input order), value (median, app peak KiB)."""
    env = json.loads((folder/"env.json").read_text())
    assert all(env[k] == v for k, v in metadata(programs, seed).items())
    for stem in ("builds", "inputs", "timing"):
        assert env[stem] == digest((folder/(stem+".csv")).read_bytes())
    inputs = [r for _, _, r in native.inputs(seed).values()]
    assert native.read(folder/"inputs.csv") == [{k:str(v) for k,v in r.items()} for r in inputs]
    apps = matrix(programs)
    builds = native.read(folder/"builds.csv")
    for (key, src), row in zip(apps.items(), builds, strict=True):
        assert (row["mode"], row["task"], int(row["idx"])) == key and row["name"] == native.name(key)
        assert row["source"] == native.source_hash(src) and len(bytes.fromhex(row["binary"])) == 32
        assert min(int(row[k]) for k in ("ns", "child_ns", "size")) > 0
        if verbose:
            print("build", seed, row["name"], "bytes", row["size"], "ms",
                  *(f"{int(row[k])/1e6:.3f}" for k in ("ns", "child_ns")))

    groups = {}
    events = native.read(folder/"timing.csv")
    for (left, right, plan), row in zip(schedule(apps, seed), events, strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        c, app, p, q = (int(row[k]) for k in ("ns_c", "ns_app", "peak_c", "peak_app"))
        assert min(c, app, p, q) > 0
        key = (*right, left[0], plan["order"])
        groups.setdefault(key, []).append((app/c, q, plan["flip"], app))
    stats = {}
    for key, group in groups.items():
        ratios, peaks, flips, times = zip(*group)
        assert len(group) == native.ROUNDS and sum(flips) == native.ROUNDS//2
        stats[key] = median(ratios), max(peaks)
        if verbose:
            by_flip = [median(r for r,_,f,_ in group if f==i) for i in (0,1)]
            print("cell", seed, *key, "us", f"{median(times)/native.REPS/1000:.3f}", "quartiles",
                  *(f"{v:.5f}" for v in quantiles(ratios, method="inclusive")),
                  "AB/BA", *(f"{v:.5f}" for v in by_flip), "KiB", max(peaks))
    if verbose:
        print("checked", seed, len(events), "pairs", len(stats), "cells")
    return stats


def results(programs=PROGRAMS, *, strong=False, verbose=False):
    """Worst direct median and peak KiB over 4 cells, or 12 for B4 in the sensitivity check."""
    runs = [replay(HERE/name, seed, programs, verbose=verbose)
            for name, seed in zip(native.SERIES, SEEDS, strict=True)]
    answer = {}
    for key in matrix(programs):
        blocks = {}
        for ref in references(key[0]):
            block = [run[(*key, ref, order)] for run in runs for order in native.ORDERS]
            blocks[ref] = block
            if verbose:
                warn = key[0] == "c" and any(not .95 <= r <= 1.05 for r, _ in block)
                print(native.name(key), "vs", ref, *(f"{r:.5f}" for r,_ in block),
                      max(p for _,p in block), *(["noise"] if warn else []))
        primary = tuple(map(max, zip(*blocks["c"])))
        all_c = tuple(map(max, zip(*(v for block in blocks.values() for v in block))))
        answer[key] = all_c if strong else primary
        if verbose and key[0] == "b4":
            print(native.name(key), "max vs c", f"{primary[0]:.5f}", primary[1],
                  "max vs all C", f"{all_c[0]:.5f}", all_c[1])
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--programs", type=Path, default=PROGRAMS)
    args = parser.parse_args()
    actions = sum(map(bool, (args.new, args.sanitize, args.verify)))
    if (not __debug__ or actions > 1 or (args.second and not actions)
            or bool(args.kit) != bool(args.new or args.sanitize)):
        parser.error("keep assertions, use --kit with either --new or --sanitize")
    if args.new and args.new.exists():
        parser.error("need a fresh directory")
    seed = SEEDS[args.second]
    if args.kit:
        collect(args.kit.resolve(), args.new, seed, args.sanitize, args.programs)
    if args.new or args.verify:
        replay(args.new or args.verify, seed, args.programs, verbose=True)
    elif not args.sanitize:
        results(args.programs, verbose=True)
