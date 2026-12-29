"""Price action order on six established B4 inputs, with and without --array-shrink."""
from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

import array_cost as prior
from array_cost import FIELDS, HERE, LARGE, PROFILES, ROUNDS, TAGS, assess, display, environment, stamp
from driver_check import FLAG
from loan_kits import ORDER, manifest

BASE = "4df125b6eb7ff5fc2397a871e3b796d553b2ee16"
SEEDS = {"first": 28251, "repeat": 28252}
CASES = prior.CASES["large"]
VARIANTS = {tag + "-" + mode: (tag, mode == "shrink")
            for mode, tag in product(("plain", "shrink"), TAGS)}
SOURCES = """
    loan_cost.py LOAN_COST_PLAN.md loan_kits.py loan-action/kits.json
    stage_loan.sh loan_action.nova array_cost.py check_split_cost.py driver_meter.c
    native_time.py profile_cost.py series_install.py array-cost/inputs.json
    array-cost/first/manifest.json array-cost/repeat/manifest.json
""".split()


def sources(revision):
    # Include the entire compiler tree (also imports and source assemblers).
    assert len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
    sp.run(["git", "merge-base", "--is-ancestor", BASE, revision], check=True, cwd=HERE)
    # Older series fingerprinted the staged variant. Resolve names in the
    # measured tree, so the archived manifest remains verifiable after integration.
    names = SOURCES.copy()
    if not sp.check_output(["git", "ls-tree", revision, "--", "stage_loan.sh"], cwd=HERE):
        names[names.index("stage_loan.sh")] = "scalar.nova"
        names[names.index("loan_action.nova")] = "locals.nova"
    refs = [revision + ":compiler", *(f"{revision}:./{name}" for name in names)]
    ids = sp.check_output(["git", "rev-parse", *refs], cwd=HERE, text=True).splitlines()
    return dict(zip(["compiler_tree", *names], ids, strict=True))


def clean():
    assert not sp.check_output(["git", "status", "--porcelain"], cwd=HERE), "use a clean checkout"
    return sp.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()


def schedule(seed):
    rng = Random(seed)
    blocks = [[] for _ in range(ROUNDS)]
    for (command, name), tag, pair in product(CASES, VARIANTS, ("action", "control")):
        orders = ["AB", "BA"] * (ROUNDS // 2)
        rng.shuffle(orders)
        for block, order in zip(blocks, orders, strict=True):
            block.append((command, name, tag, pair, order))
    for i, block in enumerate(blocks):
        rng.shuffle(block)
        for key in block:
            yield i, *key


def check_stamp(value):
    size, digest = value
    assert type(size) is int and size > 0
    assert len(digest) == 64 and len(bytes.fromhex(digest)) == 32


def references():
    inputs = json.loads((HERE / "array-cost/inputs.json").read_text())
    assert tuple(inputs) == LARGE and len(LARGE) == 6 and len(CASES) == 13
    replies = {}
    for series, seed in prior.SEEDS.items():
        doc = json.loads((HERE / "array-cost" / series / "manifest.json").read_text())
        assert doc["seed"] == seed and doc["batches"]["large"] == list(LARGE)
        assert inputs == {name: doc["inputs"][name] for name in LARGE}
        assert doc["builds"] == prior.identities()
        for profile, (command, name) in product(PROFILES, CASES):
            key = f"{profile} {command} {name}"
            output = doc["stdout"][key]
            if command == "emit":
                check_stamp(output)
            else:
                assert output == stamp(b"" if command == "check" else b"0\n" * len(LARGE))
            assert replies.setdefault(key, output) == output
    assert len(replies) == 26
    # Owner and counter have different C on each large input.
    for name in LARGE:
        assert replies[f"owner emit {name}"] != replies[f"counter emit {name}"]
    return inputs, replies


def identities():
    records = json.loads((HERE / "loan-action/kits.json").read_text())
    old = prior.identities()
    assert len(records) == len(VARIANTS) == 8
    builds = {}
    for label, (tag, shrink) in VARIANTS.items():
        entry, = [r for r in records if r["tag"] == tag and r["shrink"] is shrink]
        assert entry["a"]["SHA256SUMS"] == old["kits"][tag]["B" if shrink else "A"]
        front = "front.txt" if shrink else "front-push.txt"
        oracle = "loan-order-shrink.txt" if shrink else "loan-order-classic.txt"
        assert entry["reports"] == {
            "loan_front.py": stamp((HERE / "loan-action" / front).read_bytes())[1],
            "loan_order_oracle.py": stamp((HERE / oracle).read_bytes())[1],
        }
        pair = builds[label] = {side: entry[side.lower()] for side in "AB"}
        for files in pair.values():
            assert set(files) == {"SHA256SUMS", *ORDER}
            for key, digest in old["common"].items():
                assert files[key] == digest
            for digest in files.values():
                assert len(digest) == 64 and len(bytes.fromhex(digest)) == 32
        assert pair["A"]["SHA256SUMS"] != pair["B"]["SHA256SUMS"]
    return builds


def verify(roots, builds):
    plain, arrays, trial = roots
    kits = {}
    for label, (tag, shrink) in VARIANTS.items():
        kits[label, "A"] = (arrays if shrink else plain) / tag
        kits[label, "B"] = trial / ("B" if shrink else "B-plain") / tag
        for side in "AB":
            path = kits[label, side]
            assert manifest(path) == builds[label][side], (label, side)
    return kits


def prepare(root, inputs):
    docs = prior.documents()
    paths = {}
    for name in LARGE:
        raw = docs[name][0]
        assert stamp(raw) == inputs[name], name
        path = root / name
        path.write_bytes(raw)
        paths["check", name] = path, ()
        paths["emit", name] = path, (FLAG,)
    paths["check-series", "large"] = Path("/dev/null"), [root / n for n in LARGE]
    return paths


def warm(kits, paths, expected):
    replies = {}
    for (command, name), tag, side in product(CASES, VARIANTS, "AB"):
        key = (tag.split("-")[0], command, name)
        src, args = paths[command, name]
        with src.open("rb") as stream:
            p = sp.run([kits[tag, side] / command, *args], stdin=stream, capture_output=True)
        assert p.returncode == 0 and not p.stderr, (key, tag, side, p.returncode, p.stderr)
        assert stamp(p.stdout) == expected[" ".join(key)], (key, tag, side)
        reply = (p.returncode, p.stdout, p.stderr)
        assert replies.setdefault(key, reply) == reply, (key, tag, side)
    return replies


def sample(root, exe, src, paths):
    # As in series_cost.sample. Use blocking waits at both levels, with
    # an external deadline for the whole run instead of polling each process.
    point = root / "sample"
    point.unlink(missing_ok=True)
    args = [root / "meter", point, exe, *paths]
    with src.open("rb") as stream, (root / "out").open("wb") as out, (root / "err").open("wb") as err:
        proc = sp.run(args, stdin=stream, stdout=out, stderr=err)
    ns, rss = map(int, point.read_text().split())
    assert ns > 0 and rss >= 0
    return ns, rss, (proc.returncode, (root / "out").read_bytes(), (root / "err").read_bytes())


def measure(root, kits, paths, replies, key):
    _, command, name, tag, pair, order = key
    expected = replies[tag.split("-")[0], command, name]
    values = {}
    for side in order:
        exe = kits[tag, "A" if pair == "control" else side] / command
        ns, rss, reply = sample(root, exe, *paths[command, name])
        assert reply == expected, (key, side)
        values[side] = ns, rss
    (a, x), (b, y) = values["A"], values["B"]
    return (*key, a, b, x, y)


def collect(folder, roots, seed):
    rev = clean()
    inputs, stdout = references()
    builds = identities()
    kits = verify(roots, builds)
    meta = environment()
    meta.update(seed=seed, base=BASE, revision=rev, sources=sources(rev),
                inputs=inputs, stdout=stdout, builds=builds)
    folder.mkdir()
    raw = folder / "raw.csv"
    record = folder / "manifest.json"
    with TemporaryDirectory() as work:
        root = Path(work)
        paths = prepare(root, inputs)
        sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"], cwd=HERE, check=True)
        meta["meter"] = stamp((root / "meter").read_bytes())
        replies = warm(kits, paths, stdout)
        record.write_text(json.dumps(meta, indent=1) + "\n")
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule(seed):
                writer.writerow(measure(root, kits, paths, replies, key))
        assert meta["meter"] == stamp((root / "meter").read_bytes())
        assert inputs == {n: stamp((root / n).read_bytes()) for n in LARGE}
    assert kits == verify(roots, builds) and meta["cpu"] == sorted(os.sched_getaffinity(0))
    assert clean() == rev
    meta["raw"] = stamp(raw.read_bytes())
    record.write_text(json.dumps(meta, indent=1) + "\n")


def read_rows(reader, seed):
    # Same ten columns as array_cost. Here every observation must be paired.
    assert next(reader, None) == FIELDS
    groups = {}
    for row, key in zip(reader, schedule(seed), strict=True):
        assert row[:6] == list(map(str, key)), (row, key)
        a, b, x, y = map(int, row[6:])
        assert a > 0 and b > 0 and x >= 0 and y >= 0
        assert row[6:] == list(map(str, (a, b, x, y)))
        groups.setdefault(key[1:-1], []).append((key[-1], a, b, x, y))
    assert len(groups) == 208 and all(len(g) == ROUNDS for g in groups.values())
    return groups


def read(folder, seed):
    meta = json.loads((folder / "manifest.json").read_text())
    assert set(meta) == set(("cpu model system python libc cc seed base revision sources "
                             "inputs stdout builds meter raw").split())
    assert meta.pop("seed") == seed and meta["base"] == BASE
    cpu, = meta["cpu"]
    assert type(cpu) is int and cpu >= 0
    assert meta["model"] and meta["system"].startswith("Linux-") and "x86_64" in meta["system"]
    assert meta["python"] and len(meta["libc"]) == 2 and len(meta["cc"]) == 2
    assert meta["sources"] == sources(meta["revision"])
    assert (meta["inputs"], meta["stdout"]) == references()
    assert meta["builds"] == identities()
    check_stamp(meta["meter"])
    raw = folder / "raw.csv"
    assert meta.pop("raw") == stamp(raw.read_bytes())
    with raw.open(newline="") as stream:
        return meta, read_rows(csv.reader(stream), seed)


def report(parent, details):
    runs = {seed: read(parent / name, seed) for name, seed in SEEDS.items()}
    first, repeat = runs.values()
    assert first[0] == repeat[0], "different series manifests"
    passed = True
    for seed, (_, groups) in runs.items():
        cells = {}
        for case, tag in product(CASES, VARIANTS):
            key = *case, tag
            cells[key] = assess(groups[(*key, "action")], groups[(*key, "control")])
        columns = next(iter(cells.values()))[0]
        print("seed command name tag", *columns, "gate")
        for key, (metrics, gate) in cells.items():
            if details or gate != "pass":
                print(seed, *key, *map(display, metrics.values()), gate)
        good = sum(g == "pass" for _, g in cells.values())
        passed &= good == len(cells)
        missing = sum(v for m, _ in cells.values() for k, v in m.items() if k.startswith("missing_"))
        print(seed, "passed", good, "/", len(cells), "missing_RSS", missing)
        for column in ("ratio", "AB", "BA", "AA", "AA_AB", "AA_BA", "RSS_ratio",
                       "peak_A", "peak_B", "peak_AA"):
            values = [m[column] for m, _ in cells.values() if m.get(column) is not None]
            if values:
                print(" ", column, display(min(values)), display(max(values)))
    print("both series", "pass" if passed else "fail")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path, help="new directory outside the checkout")
    mode.add_argument("--parent", type=Path)
    parser.add_argument("--kits", type=Path, nargs=3, metavar=("PLAIN", "ARRAY", "TRIAL"))
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if not __debug__ or bool(args.new) != bool(args.kits):
        parser.error("keep assertions, use --kits PLAIN ARRAY TRIAL only with --new")
    if args.new:
        args.new.mkdir()
        roots = [p.resolve() for p in args.kits]
        for series, seed in SEEDS.items():
            print("collecting", series, seed, file=sys.stderr, flush=True)
            collect(args.new / series, roots, seed)
    report(args.new or args.parent, args.details)
