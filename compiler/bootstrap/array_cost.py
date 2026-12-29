"""Price B4 remove/truncate on unchanged inputs and newly admitted programs."""
from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import quantiles
import subprocess as sp
from tempfile import TemporaryDirectory

from check_split_cost import FIELDS, display, timing
from driver_check import FLAG
from native_check import CC
from native_time import stamp
from profile_cost import documents, LARGE, PROFILES
from series_cost import sample
from series_install import contents, HERE, TAGS
from series_reply import project

BASE = "f6b29748d6e20183c161992075464960021686c9"
SEEDS = {"first": 28231, "repeat": 28232}
ROUNDS = 128
SMALL = ("scores", "stack_loop", "owner", "resize")
BATCHES = {"large": LARGE, "small": SMALL}
CASES = {batch: [*product(("check", "emit"), names), ("check-series", batch)]
         for batch, names in BATCHES.items()}
SOURCES = """
    array_cost.py ARRAY_COST_PLAN.md array-cost/inputs.json array-change/matrix.json
    check-install-results/matrix.json check_split_cost.py driver_meter.c driver_check.py
    native_check.py native_time.py profile_cost.py series_cost.py series_install.py
    series_replay.py series_reply.py
""".split()


def sources(revision):
    assert len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
    refs = [f"{revision}:./{name}" for name in SOURCES]
    ids = sp.check_output(["git", "rev-parse", *refs], cwd=HERE, text=True).splitlines()
    return dict(zip(SOURCES, ids, strict=True))


def schedule(seed):
    rng = Random(seed)
    blocks = [[] for _ in range(ROUNDS)]
    for (command, name), tag, pair in product(CASES["large"], TAGS, ("array", "control")):
        orders = ["AB", "BA"] * (ROUNDS // 2)
        rng.shuffle(orders)
        for block, order in zip(blocks, orders, strict=True):
            block.append((command, name, tag, pair, order))
    for i, block in enumerate(blocks):
        block.extend((*case, tag, "single", "B") for case, tag in product(CASES["small"], TAGS))
        rng.shuffle(block)
        for key in block:
            yield i, *key


def small_inputs():
    # Keep the four admissions on the same baseline even in a later checkout.
    files = {}
    for name in SMALL:
        folder = "examples/v01" if name == "scores" else "versus_c/llvm01"
        spec = f"{BASE}:compiler/{folder}/{name}.nova"
        files[name] = sp.check_output(["git", "cat-file", "blob", spec], cwd=HERE)
    return files


def inputs(small):
    pinned = json.loads((HERE / "array-cost/inputs.json").read_text())
    assert tuple(pinned) == LARGE and tuple(small) == SMALL
    return {**pinned, **{name: stamp(data) for name, data in small.items()}}


def identities():
    installed = json.loads((HERE / "check-install-results/matrix.json").read_text())
    trial = json.loads((HERE / "array-change/matrix.json").read_text())
    ids, common = {}, {}
    for tag in TAGS:
        old, = [r for r in installed if r["tag"] == tag and r["options"] == ["--with-series"]]
        new = trial[tag]["e0c0p0"]
        ids[tag] = {"A": old["manifest"], "B": new["SHA256SUMS"][1]}
        for key in ("prefix.h", "c11.sh"):
            assert common.setdefault(key, new[key][1]) == new[key][1]
    return dict(kits=ids, common=common)


def verify(kits):
    ids = identities()
    commands = {"check", "check-series", "emit"}
    for tag, side in product(TAGS, "AB"):
        kit = kits[side] / tag
        assert stamp((kit / "SHA256SUMS").read_bytes())[1] == ids["kits"][tag][side], (tag, side)
        files = contents(kit)
        assert set(files) == commands | {"SHA256SUMS", "prefix.h", "c11.sh"}
        assert {k for k, (_, executable) in files.items() if executable} == commands
        for key, digest in ids["common"].items():
            assert files[key][0] == digest
    return ids


def prepare(root, small):
    docs = documents()
    files = {name: docs[name][0] for name in LARGE}
    files.update(small)
    assert {k: stamp(v) for k, v in files.items()} == inputs(small)
    paths = {}
    for name, raw in files.items():
        path = root / name
        path.write_bytes(raw)
        paths["check", name] = path, ()
        paths["emit", name] = path, (FLAG,)
    for batch, names in BATCHES.items():
        paths["check-series", batch] = Path("/dev/null"), [root / n for n in names]
    return paths


def warm(root, kits, paths):
    replies = {}
    for batch, cases in CASES.items():
        for (command, name), tag, side in product(cases, TAGS, "AB" if batch == "large" else "B"):
            exe = kits[side] / tag / command
            _, _, reply = sample(root, exe, *paths[command, name])
            status, out, err = reply
            assert status == 0 and not err, (tag, side, command, name, err)
            if command == "check-series":
                assert out == project([(0, b"")] * len(BATCHES[name]))
            else:
                assert bool(out) == (command == "emit")
            key = tag.split("-")[0], command, name
            assert replies.setdefault(key, reply) == reply, (tag, side, command, name)
    return replies


def measure(root, kits, paths, replies, key):
    _, command, name, tag, pair, order = key
    expected = replies[tag.split("-")[0], command, name]
    # Columns always follow logical sides, including BA. For AA both sides run A.
    values = {"A": (None, None)}
    for side in order:
        exe = kits["A" if pair == "control" else side] / tag / command
        ns, rss, reply = sample(root, exe, *paths[command, name])
        assert reply == expected, (key, side)
        values[side] = ns, rss
    (a, x), (b, y) = values["A"], values["B"]
    return (*key, a, b, x, y)


def environment():
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1, "pin one available CPU with taskset"
    assert platform.system() == "Linux" and platform.machine() == "x86_64"
    assert not any(k.startswith("MALLOC_") or k in ("GLIBC_TUNABLES", "LD_PRELOAD") for k in os.environ)
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    return dict(cpu=cpu, model=model, system=platform.platform(), python=platform.python_version(),
                libc=platform.libc_ver(), cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0]
                                              for cc in CC])


def collect(folder, kits, seed):
    meta = environment()
    meta.update(seed=seed, base=BASE, builds=verify(kits))
    rev = sp.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    meta.update(revision=rev, sources=sources(rev))
    clean = ["git", "diff", "--exit-code", rev, "--", *SOURCES]
    sp.run(clean, cwd=HERE, check=True)
    folder.mkdir()
    raw = folder / "raw.csv"
    manifest = folder / "manifest.json"
    with TemporaryDirectory() as work:
        root = Path(work)
        small = small_inputs()
        meta["inputs"] = inputs(small)
        meta["batches"] = BATCHES
        paths = prepare(root, small)
        sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"], cwd=HERE, check=True)
        meta["meter"] = stamp((root / "meter").read_bytes())
        replies = warm(root, kits, paths)
        meta["stdout"] = {" ".join(k): stamp(r[1]) for k, r in replies.items()}
        manifest.write_text(json.dumps(meta, indent=1) + "\n")
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule(seed):
                writer.writerow(measure(root, kits, paths, replies, key))
    assert meta["builds"] == verify(kits) and meta["cpu"] == sorted(os.sched_getaffinity(0))
    sp.run(clean, cwd=HERE, check=True)
    meta["raw"] = stamp(raw.read_bytes())
    manifest.write_text(json.dumps(meta, indent=1) + "\n")


def read_rows(reader, seed):
    assert next(reader, None) == FIELDS
    groups = {}
    for row, key in zip(reader, schedule(seed), strict=True):
        assert row[:6] == list(map(str, key)), (row, key)
        a, b, x, y = row[6:]
        if key[-1] == "B":
            assert a == x == ""
            a = x = None
        else:
            a, x = int(a), int(x)
            assert a > 0 and x >= 0
        b, y = int(b), int(y)
        assert b > 0 and y >= 0
        assert row[6:] == [str(v) if v is not None else "" for v in (a, b, x, y)]
        groups.setdefault(key[1:-1], []).append((key[-1], a, b, x, y))
    assert len(groups) == 140 and all(len(g) == ROUNDS for g in groups.values())
    return groups


def read(folder, seed):
    meta = json.loads((folder / "manifest.json").read_text())
    assert meta.pop("seed") == seed and meta["base"] == BASE and len(meta["cpu"]) == 1
    assert meta["sources"] == sources(meta["revision"])
    assert meta["inputs"] == inputs(small_inputs()) and meta["builds"] == identities()
    assert meta["batches"] == {k: list(v) for k, v in BATCHES.items()}
    for size, digest in (meta["meter"], *meta["stdout"].values()):
        assert size >= 0 and len(bytes.fromhex(digest)) == 32
    assert meta["meter"][0] > 0
    assert len(meta["stdout"]) == 44
    for profile, cases in product(PROFILES, CASES.values()):
        for command, name in cases:
            out = meta["stdout"][f"{profile} {command} {name}"]
            if command == "emit":
                assert out[0] > 0
            else:
                assert out == stamp(b"" if command == "check" else b"0\n" * len(BATCHES[name]))
    raw = folder / "raw.csv"
    assert meta.pop("raw") == stamp(raw.read_bytes())
    with raw.open(newline="") as stream:
        return meta, read_rows(csv.reader(stream), seed)


def quartiles(values):
    if not values:
        return [None] * 3
    if len(values) == 1:
        return [values[0]] * 3
    return quantiles(values, method="inclusive")


def assess(rows, controls=None):
    """Report quartiles even when a group misses its predeclared limit."""
    assert len(rows) == ROUNDS
    _, a, b, x, y = zip(*rows)
    metrics = dict(n=len(rows))
    failed = []
    peak = max(y)
    if controls is not None:
        assert len(controls) == ROUNDS
        # The three time limits use medians of paired ratios.
        for pair, fields in ((rows, "p25 ratio p75 AB BA wins"),
                             (controls, "AA25 AA AA75 AA_AB AA_BA AA_wins")):
            metrics.update(zip(fields.split(), timing(pair), strict=True))
        failed.extend(k for k in ("ratio", "AB", "BA") if metrics[k] > 1.10)
        if not .95 <= metrics["AA"] <= 1.05:
            failed.append("noise")
        extra = [v for row in controls for v in row[-2:]]
        metrics.update(missing_AA=extra.count(0), peak_AA=max(extra))
        peak = max(peak, max(x), max(extra))
    sides = [("B", b, y)] if controls is None else [("A", a, x), ("B", b, y)]
    for side, wall, rss in sides:
        for unit, values in (("ns", wall), ("KiB", [v for v in rss if v])):
            for suffix, value in zip(("25", "", "75"), quartiles(values), strict=True):
                metrics[side + "_" + unit + suffix] = value
        metrics["missing_" + side] = rss.count(0)
        metrics["peak_" + side] = max(rss) or None
    if controls is not None:
        # RSS uses the ratio of medians. A missing reading also fails in AA.
        if metrics["missing_A"] or metrics["missing_B"] or metrics["missing_AA"]:
            failed.append("missing_RSS")
        metrics["RSS_ratio"] = None
        if not metrics["missing_A"] and not metrics["missing_B"]:
            metrics["RSS_ratio"] = metrics["B_KiB"] / metrics["A_KiB"]
            if metrics["RSS_ratio"] > 1.10:
                failed.append("RSS_ratio")
    if peak > 65536:
        failed.append("peak")
    return metrics, ",".join(failed) or "pass"


def report(parent, details):
    runs = {seed: read(parent / series, seed) for series, seed in SEEDS.items()}
    first, repeat = runs.values()
    assert first[0] == repeat[0], "different series manifests"
    passed = True
    for seed, (_, groups) in runs.items():
        for batch, cases in CASES.items():
            cells = {}
            for case, tag in product(cases, TAGS):
                key = (*case, tag)
                if batch == "large":
                    cells[key] = assess(groups[(*key, "array")], groups[(*key, "control")])
                else:
                    cells[key] = assess(groups[(*key, "single")])
            columns = next(iter(cells.values()))[0]
            print("seed command name tag", *columns, "gate")
            for key, (metrics, gate) in cells.items():
                if details or gate != "pass" or batch == "small":
                    print(seed, *key, *map(display, metrics.values()), gate)
            good = sum(g == "pass" for _, g in cells.values())
            passed &= good == len(cells)
            missing = sum(v for m, _ in cells.values() for k, v in m.items() if k.startswith("missing_"))
            limit = "passed" if batch == "large" else "peak_ok"
            print(seed, batch, limit, good, "/", len(cells), "missing_RSS", missing)
            for column in ("ratio", "AB", "BA", "AA", "AA_AB", "AA_BA", "RSS_ratio",
                           "peak_A", "peak_B", "peak_AA"):
                values = [m[column] for m, _ in cells.values() if m.get(column) is not None]
                if values:
                    print(" ", column, display(min(values)), display(max(values)))
    print("both series", "pass" if passed else "fail")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--parent", type=Path)
    parser.add_argument("--kits", type=Path, nargs=2, metavar=("A", "B"))
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if not __debug__ or bool(args.new) != bool(args.kits):
        parser.error("keep assertions, use --kits A B with --new, omit with --parent")
    if args.new:
        args.new.mkdir()
        kits = dict(zip("AB", (p.resolve() for p in args.kits), strict=True))
        for series, seed in SEEDS.items():
            print("collecting", series, seed, flush=True)
            collect(args.new / series, kits, seed)
    report(args.new or args.parent, args.details)
