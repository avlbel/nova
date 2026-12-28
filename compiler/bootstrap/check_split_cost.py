"""Measure standalone B4 checks in pairs. Replay both runs without compilers."""
from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
from tempfile import TemporaryDirectory

from check_split import build, FILES
from native_check import check, CC
from native_time import stamp, validate
from series_cost import sample
from series_local import cases, SHORT
from series_replay import HERE, TAGS
from series_reply import project
from unify_cost import inputs, SPLIT_MAIN

SEEDS = {"first": 28221, "repeat": 28222}
FIELDS = "round command name tag pair order left_ns right_ns left_KiB right_KiB".split()
SOURCES = """
    check_split_cost.py check_split.py check_split_sources.sh split_body.c split_sources.sh
    native_check_driver.c series_check.c driver_meter.c probe_arrays.h emit_diagnostics.h
    native_check.nova series_replay.py series_local.py series_cost.py series_reply.py
    native_check.py native_series_check.py native_time.py driver_time.py driver_check.py
    unify_cost.py profile_cost.py owner_sources.sh counter_sources.sh discard_sources.sh
    b4_sources.sh pack_owner.sh bridge.c ../runtime01.h emit_runtime.h arithmetic_runtime.h
    views_runtime.h emit_driver.c lexer.nova names.nova fields.nova headers.nova
    literals.nova expr.nova program.nova bind.nova order.nova signature.nova
    projection.nova locals.nova scalar.nova discard_call.nova owner.nova emit.nova
    arithmetic.nova owner_emit.nova counter.nova ../versus_c/integration/sensor.nova
    ../versus_c/stream/work.nova
""".split()


def sources(revision):
    # Read the recorded commit, not the current index or the user's working tree.
    assert len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
    tree = sp.check_output(["git", "ls-tree", revision, "--", *SOURCES], cwd=HERE, text=True)
    ids = {path: sha for _, kind, sha, path in map(str.split, tree.splitlines()) if kind == "blob"}
    assert set(ids) == set(SOURCES), set(SOURCES) - set(ids)
    return ids


def documents():
    single = inputs("split")
    # Both profiles use common.nova followed by the same fragment as split emit.
    tail = (HERE / "native_check.nova").read_bytes()
    plain = single["common_check"][0]
    assert plain.endswith(tail)
    phases = single["owner_split"][0].removeprefix(single["owner_src"][0])
    assert phases == single["counter_split"][0].removeprefix(single["counter_src"][0])
    single["split_check"] = plain.removesuffix(tail) + phases, "ok"
    batches = cases()
    batches["alternate"] = [(single["dense_error"][0], 2), (single["small"][0], 0)] * 8
    assert len(single) == 27 and len(batches) == 29
    docs = {("check", n): [(raw, 0 if code == "ok" else 2)] for n, (raw, code) in single.items()}
    docs.update({("check-series", n): rows for n, rows in batches.items()})
    return docs, {raw: code for raw, code in single.values()}


def tier(command, name):
    if command == "check":
        return "large" if name in (*SPLIT_MAIN, "split_check") else "absolute"
    if name not in SHORT:
        return "large"
    return "absolute" if name == "small1" else "relative"


def rounds(command, name):
    if command == "check":
        return 128
    return 256 if name in SHORT else 64


def schedule(docs, seed):
    rng = Random(seed)
    # Spread the shorter series across the run, with controls in the same round.
    blocks = [[] for _ in range(256)]
    for (command, name), tag in product(docs, TAGS):
        n = rounds(command, name)
        selected = rng.sample(range(len(blocks)), n)
        for pair in ("split", "control"):
            order = ["AB", "BA"] * (n // 2)
            rng.shuffle(order)
            for i, direction in zip(selected, order, strict=True):
                blocks[i].append((command, name, tag, pair, direction))
    for i, block in enumerate(blocks):
        rng.shuffle(block)
        for key in block:
            yield i, *key


def oracle(exe, docs):
    # Check every position in a fresh process, including repeated texts.
    errors = {}
    for items in docs.values():
        for raw, rc in items:
            status, err = check(exe, raw)
            assert status == rc
            if err:
                assert errors.setdefault(stamp(raw)[1], err.decode()) == err.decode()
    return errors


def expected(docs, codes, errors):
    replies, info = {}, {}
    used = set()
    for key, items in docs.items():
        command, name = key
        stamps, rows = [], []
        for raw, rc in items:
            size, digest = stamp(raw)
            stamps.append([size, digest])
            err = errors.get(digest, "").encode()
            if rc:
                used.add(digest)
            # The only additional refusal in cases()["mixed"] is an incomplete header.
            code = codes.get(raw, "E_SYNTAX" if rc else "ok")
            validate(raw, code, "check", (rc, b"", err))
            rows.append((rc, err))
        if command == "check":
            [(status, stderr)] = rows
            stdout = b""
        else:
            status, stdout, stderr = 0, project(rows), b""
        replies[key] = status, stdout, stderr
        info.setdefault(command, {})[name] = dict(inputs=stamps, status=status,
                                                  stdout=stamp(stdout), stderr=stamp(stderr))
    assert used == set(errors)
    return replies, info


def warm(root, docs, replies):
    paths = {}
    for key, items in docs.items():
        command, name = key
        files = []
        for i, (raw, _) in enumerate(items):
            path = root / f"{command}-{name}-{i}"
            path.write_bytes(raw)
            files.append(path)
        paths[key] = (files[0], ()) if command == "check" else (Path("/dev/null"), files)
        for tag, variant in product(TAGS, "ab"):
            _, _, reply = sample(root, root / tag / variant / command, *paths[key])
            assert reply == replies[key], (key, tag, variant)
    return paths


def collect(folder, kits, seed):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1, "pin one available CPU with taskset"
    allocator = {k: v for k, v in os.environ.items() if k.startswith("MALLOC_") or k == "GLIBC_TUNABLES"}
    assert not allocator
    rev = sp.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    clean = ["git", "diff", "--exit-code", rev, "--", *SOURCES]
    sp.run(clean, cwd=HERE, check=True)
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    meta = dict(revision=rev, sources=sources(rev), cpu=cpu, model=model, seed=seed, allocator=allocator,
                system=platform.platform(), python=platform.python_version(), libc=platform.libc_ver(),
                cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in CC])
    folder.mkdir()
    with TemporaryDirectory() as work:
        root = Path(work)
        docs, codes = documents()
        meta["builds"] = build(root, kits)
        for tag in TAGS:
            assert (root / tag / "b/check.nova").read_bytes() == docs["check", "split_check"][0][0]
        sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"], cwd=HERE, check=True)
        meta["meter"] = stamp((root / "meter").read_bytes())
        meta["errors"] = oracle(root / TAGS[0] / "a/check", docs)
        replies, meta["cases"] = expected(docs, codes, meta["errors"])
        paths = warm(root, docs, replies)
        (folder / "manifest.json").write_text(json.dumps(meta, indent=1) + "\n")
        with (folder / "raw.csv").open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule(docs, seed):
                _, command, name, tag, pair, order = key
                row = {}
                for side in order:
                    variant = "b" if pair == "split" and side == "B" else "a"
                    ns, rss, reply = sample(root, root / tag / variant / command, *paths[command, name])
                    assert reply == replies[command, name], (key, side)
                    row[side] = ns, rss
                (a, x), (b, y) = row["A"], row["B"]
                writer.writerow((*key, a, b, x, y))
    sp.run(clean, cwd=HERE, check=True)
    meta["raw"] = stamp((folder / "raw.csv").read_bytes())
    (folder / "manifest.json").write_text(json.dumps(meta, indent=1) + "\n")


def read(folder, seed, docs, codes):
    meta = json.loads((folder / "manifest.json").read_text())
    assert meta["seed"] == seed and len(meta["cpu"]) == 1 and not meta["allocator"]
    assert meta["sources"] == sources(meta["revision"])
    assert meta["cases"] == expected(docs, codes, meta["errors"])[1]
    assert set(meta["builds"]) == set(TAGS)
    for variants in meta["builds"].values():
        assert set(variants) == {"a", "b"}
        assert variants["a"]["kit_sha256"] == variants["b"]["kit_sha256"]
        for variant, name in (("a", "common_check"), ("b", "split_check")):
            build_info = variants[variant]
            assert build_info["check.nova"] == stamp(docs["check", name][0][0])
            assert build_info["build_ns"] > 0 and len(bytes.fromhex(build_info["kit_sha256"])) == 32
            for file in FILES:
                size, sha = build_info[file]
                assert size > 0 and len(bytes.fromhex(sha)) == 32
    groups = {}
    raw = folder / "raw.csv"
    assert stamp(raw.read_bytes()) == meta["raw"]
    with raw.open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for row, key in zip(reader, schedule(docs, seed), strict=True):
            assert row[:6] == list(map(str, key)), (row, key)
            a, b, x, y = map(int, row[6:])
            assert min(a, b) > 0 and min(x, y) >= 0
            groups.setdefault(key[1:-1], []).append((key[-1], a, b, x, y))
    assert sum(map(len, groups.values())) == 47104
    return meta, groups


def timing(rows):
    ratios = [b / a for _, a, b, _, _ in rows]
    orders = []
    for order in ("AB", "BA"):
        subset = [b / a for d, a, b, _, _ in rows if d == order]
        assert len(subset) * 2 == len(rows)
        orders.append(median(subset))
    q1, mid, q3 = quantiles(ratios, method="inclusive")
    return q1, mid, q3, *orders, sum(r < 1 for r in ratios)


def assess(key, groups):
    command, name, tag = key
    kind = tier(command, name)
    rows, controls = (groups[command, name, tag, pair] for pair in ("split", "control"))
    assert len(rows) == len(controls) == rounds(command, name)
    _, a, b, x, y = zip(*rows)
    direct, control = timing(rows), timing(controls)
    delta = quantiles([(j - i) / 1e6 for i, j in zip(a, b)], method="inclusive")
    # Zero ru_maxrss means missing. Never form a difference with a missing value.
    paired = [j - i for i, j in zip(x, y) if i and j]
    med_a, med_b = (median([v for v in column if v]) if any(column) else None for column in (x, y))
    mem = median(paired) if paired else None
    diff = med_b - med_a if med_a and med_b else None
    ratio = med_b / med_a if med_a and med_b else None
    extra = [v for row in controls for v in row[-2:]]
    zeros = [col.count(0) for col in (x, y, extra)]

    failed = []
    noisy = not .95 <= control[1] <= 1.05
    if kind == "absolute":
        if delta[1] > .5:
            failed.append("ms")
    else:
        if noisy:
            failed.append("noise")
        for field, value in zip(("ratio", "AB", "BA"), (direct[1], direct[3], direct[4])):
            if value > 1.10:
                failed.append(field)
    if kind == "large":
        if any(zeros):
            failed.append("missing_RSS")
        if max(max(x), max(y), max(extra)) > 65536:
            failed.append("peak")
        if not any(zeros[:2]):
            if max(mem, diff) > 8192:
                failed.append("growth")
            if command == "check-series" and ratio > 1.10:
                failed.append("RSS_ratio")
    metrics = dict(zip(COLUMNS, (
        len(rows), median(a), median(b), *direct, *delta, *control, med_a, med_b, mem, diff, ratio,
        max(x) or None, max(y) or None, max(extra) or None, *zeros), strict=True))
    return metrics, noisy, ",".join(failed) or "pass"


COLUMNS = """pairs A_ns B_ns p25 ratio p75 AB BA wins ms25 ms50 ms75
             AA25 AA AA75 AA_AB AA_BA AA_wins
             A_KiB B_KiB paired_KiB diff_KiB RSS_ratio
             max_A max_B max_AA missing_A missing_B missing_AA""".split()


def display(v):
    if v is None:
        return "-"
    return f"{v:.6f}" if isinstance(v, float) else str(v)


def report(parent, details):
    docs, codes = documents()
    results = {}
    previous = None
    print("seed tag variant check_bytes series_bytes build_seconds")
    for folder, seed in SEEDS.items():
        meta, groups = read(parent / folder, seed, docs, codes)
        for tag, variant in product(TAGS, "ab"):
            entry = meta["builds"][tag][variant]
            print(seed, tag, variant, entry["check"][0], entry["check-series"][0],
                  display(entry.pop("build_ns") / 1e9))
        # All other build fields, inputs and response hashes must repeat exactly.
        for field in ("seed", "raw", "cpu", "revision"):
            meta.pop(field)
        assert previous is None or previous == meta
        previous = meta
        results[seed] = {(*k, t): assess((*k, t), groups) for k, t in product(docs, TAGS)}

    print("seed command name tag tier", *COLUMNS, "noise gate")
    summary = {}
    for (command, name), tag in product(docs, TAGS):
        kind = tier(command, name)
        cells = {seed: data[command, name, tag] for seed, data in results.items()}
        show = details or any(noisy or gate != "pass" for _, noisy, gate in cells.values())
        for seed, (metrics, noisy, gate) in cells.items():
            summary.setdefault((seed, command, kind), []).append((metrics, noisy, gate))
            if show:
                print(seed, command, name, tag, kind, *map(display, metrics.values()), noisy, gate)
    for key, cells in summary.items():
        passed = sum(gate == "pass" for _, _, gate in cells)
        noise = sum(noisy for _, noisy, _ in cells)
        zeros = sum(m[f] for m, _, _ in cells for f in ("missing_A", "missing_B", "missing_AA"))
        print(*key, "passed", passed, "/", len(cells), "noise", noise, "missing_RSS", zeros)
        for col in ("ratio", "AB", "BA", "ms50", "AA", "paired_KiB", "diff_KiB",
                    "RSS_ratio", "max_A", "max_B", "max_AA"):
            values = [m[col] for m, _, _ in cells if m[col] is not None]
            if values:
                print(" ", col, display(min(values)), display(max(values)))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--parent", type=Path)
    parser.add_argument("--kits", type=Path)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if (not __debug__ or bool(args.new) != bool(args.kits)
            or (args.parent and args.second) or (args.new and args.details)):
        parser.error("keep assertions, use --kits with --new [--second] or --parent [--details]")
    if args.new:
        collect(args.new, args.kits.resolve(), SEEDS["repeat" if args.second else "first"])
    else:
        report(args.parent, args.details)
