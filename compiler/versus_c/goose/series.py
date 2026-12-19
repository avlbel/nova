"""Same Nova P3 tasks with the distributed, locally built tag and newer Goose."""
import argparse
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import statistics as stats
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from versus_c.calls import measure as base

TAG = "052dc6ff8d749decc0346ee1bb73dc2772385115"
TIP = "be0d98b28070d8b6538fd9ea295ee9ea14f0747d"
GOOSE = ("goose", "tag", "tip")
REF = ("c", "checked", "cpp", "rust", "goose")
ORDERS = ("random", "grouped", "short", "hits")
ROUNDS, SEED = 40, 191206


def comparisons():
    pairs = list(combinations(GOOSE, 2)) + [(m, "nova") for m in REF]
    return [(o, t, a, b) for o in ORDERS for t in base.TASKS for a, b in pairs]


def counts(order):
    return 2000 if order == "short" else 50


def plan():
    rng = Random(SEED)
    pairs = comparisons()
    flips = {}
    for pair in pairs:
        flags = [0, 1]*(ROUNDS//2)
        rng.shuffle(flags)
        flips[pair] = flags
    for i in range(ROUNDS):
        rng.shuffle(pairs)
        for j, pair in enumerate(pairs):
            yield i, j, pair, flips[pair][i]


def body(code):
    matches = re.findall(rb"^static gs_u64 report_g\(void \*events_g_data, [^\n]+\{\n.*?^}\n",
                         code, re.M | re.S)
    if len(matches) != 1:
        raise ValueError("expected one report_g definition")
    return matches[0]


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def identify(tools):
    result = {}
    for m, exe in tools.items():
        version = sp.check_output([exe, "--version"], text=True).strip()
        meta = dict(compiler_sha256=sha(exe), version=version)
        if m != "goose":
            cwd = exe.parent.parent
            rev = sp.check_output(["git", "rev-parse", "HEAD"], cwd=cwd, text=True).strip()
            assert rev == (TAG if m == "tag" else TIP)
            assert not sp.check_output(["git", "status", "--porcelain"], cwd=cwd)
            meta["commit"] = rev
        assert version.startswith("goose v2026.6-135-gbe0d98b " if m == "tip" else "goose v2026.6 ")
        result[m] = meta
    return result


def build_goose(folder, task, mode, tool):
    d = folder/f"{task}_{mode}"
    d.mkdir()
    start = perf_counter_ns()
    (d/"work.goose").write_text(base.source(task, "goose"))
    sp.run([tool, "--standalone", "--header", "go.h", "-o", "go.c", "work.goose"],
           cwd=d, check=True, timeout=90)
    generated = perf_counter_ns()
    sp.run(["cc", *base.FLAGS, "-I.", "-DGOOSE", base.P1/"driver.c", base.P1/"bridge.c",
            "go.c", "-lm", "-ldl", "-lpthread", "-o", "app"], cwd=d, check=True, timeout=90)
    elapsed = perf_counter_ns()-start
    code = (d/"go.c").read_bytes()
    info = dict(task=task, mode=mode, gen_ns=generated-start, source_sha256=sha(d/"work.goose"),
                header_sha256=sha(d/"go.h"), c_bytes=len(code), c_sha256=sha256(code).hexdigest(),
                body_sha256=sha256(body(code)).hexdigest())
    return d/"app", elapsed, info


def build(folder, tools):
    base.driver(folder, False)
    executables, builds, symbols, generated = {}, [], [], []
    jobs = [(t, m) for t in base.TASKS for m in (*REF, "nova", "tag", "tip")]
    Random(SEED+1).shuffle(jobs)
    for task, mode in jobs:
        if mode in GOOSE:
            exe, elapsed, meta = build_goose(folder, task, mode, tools[mode])
            generated.append(meta)
        else:
            exe, elapsed = base.compile_kernel(folder, task, mode)
        executables[task, mode] = exe
        builds.append(dict(task=task, mode=mode, ns=elapsed, exe_bytes=exe.stat().st_size))
        part = list(base.symbols(exe, task, mode))
        assert any(row["symbol"] == "run" for row in part)
        if mode in GOOSE:
            assert any(row["symbol"] == "report" for row in part)
        symbols.extend(part)
    base.validate(folder, executables)
    return executables, dict(builds=builds, symbols=symbols, generated=generated)


def run(root, folder, tools):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = base.environment(cpu)
    env.update(seed=SEED, rounds=ROUNDS, goose=identify(tools))
    data = {r["order"]: r for r in base.inputs(folder)}
    assert list(data) == list(ORDERS)
    assert base.read(base.HERE/"inputs.csv") == [
        {k: str(v) for k, v in r.items()} for r in data.values()]
    apps, tables = build(folder, tools)
    rows = []
    for i, j, (order, task, a, b), flip in plan():
        if j == 0:
            print("round", i+1, file=sys.stderr, flush=True)
        for side in (flip, 1-flip):
            m = (a, b)[side]
            r = data[order]
            ns, peak = base.invoke(apps[task, m], folder/order, r["count"], r[task], counts(order))
            rows.append(dict(round=i, position=j, order=order, task=task, a=a, b=b, mode=m,
                             reps=counts(order), ns=ns, peak_kib=peak))
    root.mkdir()
    for name, items in dict(**tables, results=rows).items():
        base.write(root/(name+".csv"), items)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def audit_rows(data):
    assert len(data) == 2*ROUNDS*len(comparisons())
    scores = {p: [] for p in comparisons()}
    rows = iter(data)
    for i, j, pair, flip in plan():
        order, task, a, b = pair
        times = [0, 0]
        for side in (flip, 1-flip):
            row = next(rows)
            expected = (str(i), str(j), *pair, (a, b)[side], str(counts(order)))
            assert tuple(row.get(k) for k in ("round", "position", "order", "task",
                                               "a", "b", "mode", "reps")) == expected
            assert int(row["ns"]) > 0 and int(row["peak_kib"]) > 0
            times[side] = int(row["ns"])/counts(order)/1e6
        scores[pair].append((*times, flip))
    return scores


def summarize(rows):
    a, b, order = zip(*rows)
    delta = [100*(y/x-1) for x, y, _ in rows]
    half = len(rows)//2
    ab = [d for d, flip in zip(delta, order) if not flip]
    ba = [d for d, flip in zip(delta, order) if flip]
    return (f"{stats.median(a):.6f} {stats.median(b):.6f} "+base.paired(a, b)
            +" "+" ".join(f"{stats.median(x):+.2f}" for x in (ab, ba, delta[:half], delta[half:])))


def report(root):
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"], env["rounds"]) == (SEED, ROUNDS)
    assert [env["goose"][m]["commit"] for m in ("tag", "tip")] == [TAG, TIP]
    src = base.read(root/"generated.csv")
    symbols = base.read(root/"symbols.csv")
    for task in base.TASKS:
        files = [r for r in src if r["task"] == task]
        hot = [r for r in symbols if r["task"] == task and r["mode"] in GOOSE
               and r["symbol"] == "report"]
        assert sorted(r["mode"] for r in files) == sorted(r["mode"] for r in hot) == sorted(GOOSE)
        assert all(r["source_sha256"] == sha256(base.source(task, "goose").encode()).hexdigest()
                   for r in files)
        print(task, "distinct header, all C, body, report",
              *(len({r[k+"_sha256"] for r in files}) for k in ("header", "c", "body")),
              len({r["sha256"] for r in hot}))
    print("order task A B medians_ms paired_percent [Q1,Q3] wins AB BA first second")
    for pair, rows in audit_rows(base.read(root/"results.csv")).items():
        print(*pair, summarize(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--tag", type=Path, help="compiler built at TAG in build/goose")
    parser.add_argument("--tip", type=Path, help="compiler built at TIP in build/goose")
    opts = parser.parse_args()
    if not __debug__ or bool(opts.run) != bool(opts.tip and opts.tag):
        parser.error("keep assertions, use --run DIR with both --tag and --tip")
    if opts.run:
        with tempfile.TemporaryDirectory() as tmp:
            run(opts.run, Path(tmp), dict(goose=Path(shutil.which("goose")),
                                          tag=opts.tag.resolve(), tip=opts.tip.resolve()))
    report(opts.run or HERE)
