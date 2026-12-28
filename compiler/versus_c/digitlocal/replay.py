"""Re-run the archived D134 submissions. No new agents, no changes to historical scores."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager
from itertools import product
import json
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

import local_time as trial
from local_time import rt, scan
from check_prefix import check_scan
from cases import digest
import ir01
import judge
import score

native = rt.native
ROOT = Path(__file__).resolve().parent
DRIVER = ROOT / "grid.c"
SEEDS = (201795, 201796)
IDS = range(6)
MODES = ("window", "local")
LABELS = ("c", *(f"{m}{i}" for i in IDS for m in MODES))
PAIRS = (("c", "c"), *(pair for i in IDS for pair in (
    (f"window{i}", "c"), (f"local{i}", "c"), (f"local{i}", f"window{i}"))))
FILES = (native.PROGRAMS, score.GRADES, score.SCORES, score.PREP)
META = rt.metadata
BUILD = rt.build


def sources():
    data = json.loads(native.PROGRAMS.read_text())
    assert set(data) == set(rt.TASKS)
    apps = {}
    for task in rt.TASKS:
        assert len(data[task]) == len(set(data[task])) == len(IDS)
        apps[task, "c"] = native.foreign.source(task, "c")
        for i, mode in product(IDS, MODES):
            apps[task, f"{mode}{i}"] = data[task][i]
    return apps


def generate(source, label):
    if label == "c":
        return source, None
    with scan.compiler(label[:-1]):
        comp, _ = ir01.optimize(source, compact=True, library=True, digits=True)
        return comp.build(library=True), comp.trace["work"]["digits"]


def identity(task, label, source, code, trace):
    mode = label if label == "c" else label[:-1]
    unit = code if mode == "c" else code + native.bridge(task)
    return dict(trial.identity(task, mode, source, unit, trace), mode=label)


def expected(apps):
    grades = json.loads(score.GRADES.read_text())
    versions = {k: generate(text, k[1]) for k, text in apps.items()}
    for task, i in product(rt.TASKS, IDS):
        old, new = [(task, f"{mode}{i}") for mode in MODES]
        assert apps[old] == apps[new]
        decision = grades[digest(apps[old])]["digits"]["decision"]
        assert versions[old][1] == versions[new][1] == decision
        check_scan(versions[old][0], versions[new][0], mode="local")
    return {k: identity(*k, text, *versions[k]) for k, text in apps.items()}


def metadata(seed):
    return dict(META(seed), archive={f.name: digest(f.read_bytes()) for f in FILES})


def instrumented(path, symbol):
    body = sp.check_output(["objdump", "-dr", f"--disassemble={symbol}", path], timeout=30)
    assert f"<{symbol}>:".encode() in body
    for marker in (b"__asan_report_", b"__ubsan_handle_"):
        assert marker in body, (path, symbol, marker)


def build(folder, *args, san, timed):
    row = BUILD(folder, *args, san=san, timed=timed)
    if san:
        instrumented(folder/"work.o", "solve" if row["mode"] == "c" else "fn_work")
        instrumented(folder/"driver.o", "main")
    return row


@contextmanager
def experiment():
    with patch.multiple(native, DRIVER=DRIVER, REPS=128), patch.multiple(
        rt, MODES=LABELS, PAIRS=PAIRS, SEEDS=SEEDS, sources=sources,
        generate=generate, identity=identity, expected_builds=expected,
        metadata=metadata, build=build,
    ):
        yield


def verify(tmp, san):
    """Check all arithmetic, checked exits and exact diagnostics with the D134 observer."""
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    host = (score.ROOT / "observe.c").read_text()
    grades = json.loads(score.GRADES.read_text())
    texts = sources()
    expected(texts)
    for cc in rt.CC:
        returned = trapped = 0
        for task, i in product(rt.TASKS, IDS):
            src = texts[task, f"window{i}"]
            positions, operands = judge.sites(task, src)
            assert not operands
            apps = []
            for mode in MODES:
                code, _ = generate(src, mode + str(i))
                exe = tmp / mode
                flags = rt.flags(cc, san)
                if san:
                    flags.append("-no-pie")
                if task == "T":
                    flags.append("-DTWO_SUMS")
                sp.run([cc, *flags, "-x", "c", "-", "-o", exe], timeout=60, check=True,
                       input=(code + "\n" + host).encode())
                if san:
                    instrumented(exe, "fn_work")
                apps.append(exe)
            result = judge.execute(task, apps, positions)
            assert result == grades[digest(src)]["plain"] and result["status"] == "ok"
            returned += result["returned"]
            trapped += result["trapped"]
        assert (returned, trapped) == (3576, 90)
        print(cc, "san" if san else "plain", "per mode", returned, trapped, flush=True)


def ledger():
    data = score.evaluate()
    saved = native.read(score.SCORES)
    rows = []
    for (record, _), row in zip(data, saved, strict=True):
        assert all(row[k] == str(v) for k, v in record.items())
        rows.append(dict(record, **{k: int(row[k]) for k in (
            "total", "charged", "sent", "received", "preparation")}))
    validate(rows)
    return rows


def validate(rows):
    apps = sources()
    prep = {r["task"]: int(r["preparation"]) for r in native.read(score.PREP)}
    assert prep == {"S": 315, "T": 352}
    assert Counter((r["task"], r["program"], r["positions"]) for r in rows) == {
        key: 1 for key in product(rt.TASKS, IDS, (0, 1))}
    pairs = {}
    for r in rows:
        key = r["task"], r["program"]
        assert pairs.setdefault(key, r["pair"]) == r["pair"]
        assert r["first"] == r["final"] == r["applied_first"] == r["applied_final"] == 1
        assert r["source_first"] == r["source_final"] == digest(apps[key[0], f"window{key[1]}"])
        assert r["preparation"] == prep[r["task"]]
        assert r["sent"] + r["received"] == r["total"] == r["charged"] - r["preparation"]
    assert [sum(r["charged"] for r in rows if r["positions"] == f) for f in (0, 1)] == [15085, 15342]


def profile(runs, cc):
    """Keep only direct ratios to C for pricing. Include peaks on either side."""
    assert len(runs) == 2
    runtime = {}
    noisy = 0

    def cells(task, app, ref):
        return [r[cc, task, order, app, ref] for r in runs for order in native.ORDERS]

    for task in rt.TASKS:
        for (seed, order), (ratio, pa, pr) in zip(
            product(SEEDS, native.ORDERS), cells(task, "c", "c"), strict=True
        ):
            warn = not .95 <= ratio <= 1.05
            noisy += warn
            print("control", cc, task, seed, order, f"{ratio:.6f}", pa, pr,
                  "noise" if warn else "ok")
        for i in IDS:
            old, new = (f"{m}{i}" for m in MODES)
            direct = cells(task, new, old)
            for m, label, side in (("window", old, 2), ("local", new, 1)):
                base = cells(task, label, "c")
                worst = max(r[0] for r in base)
                peak = max(max(r[1] for r in base), max(r[side] for r in direct))
                runtime[m, task, i] = worst, peak
                print("program", cc, task, i, m + "/c", *(f"{r[0]:.6f}" for r in base),
                      "worst", f"{worst:.6f}", "KiB", peak,
                      "pass_110", worst <= 1.10 and peak <= 32768)
            print("direct", cc, task, i, "local/window", *(f"{r[0]:.6f}" for r in direct),
                  "worst", f"{max(r[0] for r in direct):.6f}")
    print("noise", cc, noisy, "of", 8)
    return runtime


def prices(rows, cc, runtime):
    results = {}
    for mode, limit in product(MODES, (1.05, 1.10, 1.25)):
        arms = [score.cost.arm(rows, flag, mode, limit, runtime) for flag in (0, 1)]
        assert arms[0]["wins"] == arms[1]["wins"]
        for flag, arm in enumerate(arms):
            print("price", cc, mode, f"{limit:.2f}", "positions", flag, "charged",
                  arm["charged"], "wins", arm["wins"], "of", arm["n"],
                  "tokens", score.cost.fmt(arm["price"]))
        results[mode, limit] = arms[0]["wins"]
    return results


def report(rows, root, verbose=False):
    runs = [rt.replay(root / name, seed, verbose=verbose)
            for name, seed in zip(("first", "repeat"), SEEDS, strict=True)]
    assert runs[0][0] == runs[1][0]
    for key, row in runs[0][1].items():
        other = runs[1][1][key]
        for field in ("source", "trace", "unit", "binary", "object_hash", "text",
                      "object_text", "size", "object_size"):
            assert row[field] == other[field], (key, field)
    print("same builds", len(runs[0][1]))
    for flag in (0, 1):
        arm = score.cost.arm(rows, flag)
        print("correct", flag, arm["first"], arm["final"], "tokens",
              score.cost.fmt(arm["price"]))
    passed = True
    for cc in rt.CC:
        runtime = profile([r[2] for r in runs], cc)
        wins = prices(rows, cc, runtime)
        passed &= wins["local", 1.10] == 12 and wins["window", 1.10] < 12
    print("local improves and all pass on both profiles", passed)
    return passed


def main():
    parser = ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT/"replay")
    parser.add_argument("--verbose", action="store_true", help="print raw cell and build summaries")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.new and args.new.exists()):
        parser.error("keep assertions, use --second with --new, choose a fresh path")
    rows = ledger()
    with experiment():
        if args.new:
            seed = SEEDS[args.second]
            rt.collect(args.new, seed)
            rt.replay(args.new, seed, verbose=True)
        elif args.verify or args.sanitize:
            with TemporaryDirectory() as work:
                verify(Path(work), args.sanitize)
            for seed in SEEDS:
                rt.collect(None, seed, san=args.sanitize)
        else:
            report(rows, args.root, args.verbose)


if __name__ == "__main__":
    main()
