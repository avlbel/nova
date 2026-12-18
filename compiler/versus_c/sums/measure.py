"""Length-bounded sum vs IR and native controls. Default: verify saved pairs."""
import argparse
import json
import os
from pathlib import Path
from random import Random
import statistics as stats
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from ir01 import optimize
from versus_c.calls import measure as prior
from versus_c.sums.proof import generate

SEED, ROUNDS, REPS = 7907, 24, 10
EXTRA = ("ir", "guard", "ir_clang", "guard_clang")


def compile_extra(folder, task, mode, sanitize):
    d = folder/f"{task}_{mode}"
    d.mkdir()
    flags = list(prior.FLAGS)
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    cc = "clang" if mode.endswith("_clang") else "cc"
    start = perf_counter_ns()
    src = prior.source(task, "nova")
    if mode.startswith("guard"):
        header, sites = generate(src)
        assert set(sites) == {"summary"} and sites["summary"].upper == 78
    else:
        header = optimize(src)[0].build(True)
    (d/"generated.h").write_text(header)
    (d/"kernel.c").write_text(prior.source(task, "c"))
    sp.run([cc, "-std=c11", *flags, "-DNOVA", "-c", "kernel.c", "-o", "kernel.o"],
           cwd=d, check=True, timeout=30)
    sp.run([cc, *flags, "../driver.o", "kernel.o", "-o", "app"], cwd=d, check=True, timeout=30)
    return d/"app", perf_counter_ns()-start


def build(folder, sanitize=False):
    builds, symbols, exes = prior.build(folder, sanitize)
    modes = EXTRA[:2] if sanitize else EXTRA
    order = [(t, m) for t in prior.TASKS for m in modes]
    Random(SEED+1).shuffle(order)
    for task, mode in order:
        exe, ns = compile_extra(folder, task, mode, sanitize)
        builds.append(dict(task=task, mode=mode, ns=ns, exe_bytes=exe.stat().st_size))
        symbols.extend(prior.symbols(exe, task, mode))
        exes[task, mode] = exe
    prior.validate(folder, exes)
    return builds, symbols, exes


def matching(symbols):
    def signatures(task):
        return {(r["mode"], r["symbol"]): r["sha256"] for r in symbols if r["task"] == task}
    a, b = signatures("repeat"), signatures("same")
    assert set(a) == set(b) and all((m, "run") in a for m in (*prior.MODES, *EXTRA))
    return a == b


def schedule(same):
    rng = Random(SEED)
    pairs = []
    for order in ("random", "grouped"):
        for t in prior.TASKS:
            if same and t == "same":
                continue
            for ext in ("", "_clang"):
                for m in ("ir", "nova", "c"):
                    pairs.append((order, t, m+ext, "guard"+ext))
            if t == "repeat":
                for m in ("cpp", "rust", "goose"):
                    pairs.append((order, t, m, "guard"))
    flips = {}
    for pair in pairs:
        flags = [0, 1]*(ROUNDS//2)
        rng.shuffle(flags)
        flips[pair] = flags
    for i in range(ROUNDS):
        rng.shuffle(pairs)
        for j, pair in enumerate(pairs):
            flip = flips[pair][i]
            for side in (flip, 1-flip):
                yield dict(round=i, position=j, order=pair[0], task=pair[1],
                           base=pair[2], test=pair[3], side="AB"[side], reps=REPS)


def bench(root, folder):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = prior.environment(cpu)
    env.update(seed=SEED, rounds=ROUNDS, reps=REPS)
    data = list(prior.inputs(folder))
    assert [{k: str(v) for k, v in r.items()} for r in data] == prior.read(prior.HERE/"inputs.csv")
    fixture = {r["order"]: r for r in data}
    builds, symbols, exes = build(folder)
    results = []
    for r in schedule(matching(symbols)):
        order, task = r["order"], r["task"]
        mode = r["base" if r["side"] == "A" else "test"]
        if r["position"] == 0 and not len(results) % 2:
            print("round", r["round"]+1, file=sys.stderr, flush=True)
        ns, peak = prior.invoke(exes[task, mode], folder/order, fixture[order]["count"],
                                fixture[order][task], r["reps"])
        results.append(dict(**r, ns=ns, peak_kib=peak))
    root.mkdir()
    for name, rows in (("results", results), ("symbols", symbols), ("builds", builds)):
        prior.write(root/(name+".csv"), rows)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def report(root):
    symbols = prior.read(root/"symbols.csv")
    same = matching(symbols)
    print("repeat and same symbols identical", same)
    data = prior.read(root/"results.csv")
    groups = {}
    for row, expected in zip(data, schedule(same), strict=True):
        assert all(row[k] == str(v) for k, v in expected.items())
        assert int(row["ns"]) > 0 and int(row["peak_kib"]) > 0
        key = tuple(row[k] for k in ("order", "task", "base", "test"))
        groups.setdefault(key, {"A": [], "B": []})[row["side"]].append(int(row["ns"])/REPS/1e6)
    for key in sorted(groups):
        a, b = groups[key]["A"], groups[key]["B"]
        assert len(a) == len(b) == ROUNDS
        print(*key, f"{stats.median(a):.6f} {stats.median(b):.6f}", prior.paired(a, b))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path)
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--check-build", action="store_true")
    opts = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    if opts.sanitize or opts.check_build:
        if opts.sanitize:
            os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
        with tempfile.TemporaryDirectory() as tmp:
            builds, code, _ = build(Path(tmp), opts.sanitize)
            print("verified", len(builds), "executables and", len(code), "symbols")
    else:
        if opts.run:
            with tempfile.TemporaryDirectory() as tmp:
                bench(opts.run, Path(tmp))
        report(opts.run or HERE)
