"""Cost of the B4 receiver-path experiment. Archived runs are read-only by default."""
from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory

from array_front import position
import loan_cost as prior
from loan_cost import FIELDS, HERE, ROUNDS, TAGS, assess, display, stamp
from receiver_forward import cases as dependencies
from receiver_path_replay import builds

BASE = "c7ea5d319a7665678bf058146d65405ed2db7bb6"
SEEDS = {"first": 29071, "repeat": 29072}
FAULTS = ("nested", "tail", "later")
CASES = [*prior.CASES, *product(("check", "emit"), FAULTS), ("check-series", "errors")]
assert len(CASES) == 20 and ROUNDS == 128 and len(TAGS) == 4


def failures():
    [direct] = [raw for name, raw, code in dependencies() if name == "direct" and code == "E_BORROW"]
    body, last = direct.split(b"fn c(")
    short = b"fn c(" + last + b"\n" + body
    pad = b"x.push(0)\n" * 3072
    for name, text in zip(FAULTS, (short, short, direct), strict=True):
        if name != "nested":
            text = text.replace(b"x.remove", pad + b"x.remove")
        yield name, text


def error(name, raw, side):
    needle = b"&mut y" if side == "B" and name != "later" else b"&mut x"
    start = raw.index(needle)
    pos = position(raw.decode(), len(raw[:start].decode()))
    message = dict(code="B4_BORROW", reason="overlap", pos=pos, span=[start, start+1])
    return (json.dumps(message, separators=(",", ":")) + "\n").encode()


def expected(command, name, side):
    table = {n: error(n, raw, side) for n, raw in failures()}
    if name == "errors":
        assert command == "check-series"
        return 0, b"".join(table.values()), b""
    return 2, b"", table[name]


def identity(revision):
    assert len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
    sp.run(["git", "merge-base", "--is-ancestor", BASE, revision], check=True, cwd=HERE)
    tree = sp.check_output(["git", "rev-parse", revision + ":compiler"], text=True, cwd=HERE).strip()
    inputs, good = prior.references()
    inputs.update({n: stamp(raw) for n, raw in failures()})
    bad = {}
    for (cmd, name), side in product(CASES[len(prior.CASES):], "AB"):
        code, out, err = expected(cmd, name, side)
        bad[f"{cmd} {name} {side}"] = [code, stamp(out), stamp(err)]
    return dict(base=BASE, revision=revision, compiler_tree=tree, inputs=inputs, accepted=good,
                rejected=bad, builds=builds()[0])


def verify(roots, refs):
    kits = {}
    for tag in TAGS:
        for side, root in zip("AB", roots, strict=True):
            kit = root / tag
            assert prior.manifest(kit) == refs[tag][side]
            kits[tag, side] = kit
    return kits


def schedule(seed):
    rng = Random(seed)
    blocks = [[] for _ in range(ROUNDS)]
    for (cmd, name), tag, pair in product(CASES, TAGS, ("candidate", "control")):
        orders = ["AB", "BA"] * (ROUNDS // 2)
        rng.shuffle(orders)
        for block, order in zip(blocks, orders, strict=True):
            block.append((cmd, name, tag, pair, order))
    for i, block in enumerate(blocks):
        rng.shuffle(block)
        for key in block:
            yield i, *key


def historical(root, inputs):
    # #385 changed the live contents of checker and the three profile inputs.
    # Generate the original six texts from their recorded source revisions.
    import driver_time
    import native_check
    docs = driver_time.inputs(native_check.BASE)
    rev = "8698bce2f631fdd89cadd77eedb71966d40d7854"
    with TemporaryDirectory() as work:
        tmp = Path(work)
        stream = sp.check_output(["git", "archive", rev, "compiler/bootstrap/*.nova",
                                  "compiler/bootstrap/*.sh", "compiler/*.h"], cwd=HERE.parents[1])
        sp.run(["tar", "-x", "-C", tmp], input=stream, check=True)
        old = tmp / "compiler/bootstrap"
        parts = ("lexer names fields headers literals expr program bind order "
                 "signature projection locals scalar native_check").split()
        docs["checker"] = b"".join((old/(n + ".nova")).read_bytes() for n in parts), "ok"
        for profile in ("owner", "counter"):
            out = tmp / profile
            out.mkdir()
            sp.run(["bash", "-euc", 'source "./${1}_sources.sh"; "${1}_sources" "$2"',
                    "stage", profile, out], cwd=old, check=True)
            docs[profile + "_src"] = (out / "generator.nova").read_bytes(), "ok"
            checker = (out / "check.nova").read_bytes()
            assert docs.setdefault("common_check", (checker, "ok")) == (checker, "ok")
    paths = {}
    for name in prior.LARGE:
        raw = docs[name][0]
        assert stamp(raw) == inputs[name], name
        path = root / name
        path.write_bytes(raw)
        paths["check", name] = path, ()
        paths["emit", name] = path, (prior.FLAG,)
    paths["check-series", "large"] = Path("/dev/null"), [root/n for n in prior.LARGE]
    return paths


def prepare(root, kits, refs):
    paths = historical(root, refs["inputs"])
    for name, raw in failures():
        path = root / name
        path.write_bytes(raw)
        paths["check", name] = path, ()
        paths["emit", name] = path, (prior.FLAG,)
    paths["check-series", "errors"] = Path("/dev/null"), [root/n for n in FAULTS]
    assert set(paths) == set(CASES)
    replies = {}
    for (cmd, name), tag, side in product(CASES, TAGS, "AB"):
        src, args = paths[cmd, name]
        with src.open("rb") as stream:
            p = sp.run([kits[tag, side] / cmd, *args], stdin=stream, capture_output=True, timeout=30)
        reply = p.returncode, p.stdout, p.stderr
        if (cmd, name) in prior.CASES:
            assert not p.returncode and not p.stderr
            label = " ".join((tag.split("-")[0], cmd, name))
            assert stamp(p.stdout) == refs["accepted"][label]
            assert replies.setdefault(label, reply) == reply
        else:
            assert reply == expected(cmd, name, side), (tag, cmd, name, side, reply)
        replies[cmd, name, tag, side] = reply
    return paths, replies


def measure(root, kits, paths, replies, key):
    _, cmd, name, tag, pair, order = key
    points = {}
    for side in order:
        mode = "A" if pair == "control" else side
        ns, rss, got = prior.sample(root, kits[tag, mode] / cmd, *paths[cmd, name])
        assert got == replies[cmd, name, tag, mode], key
        points[side] = ns, rss
    (a, x), (b, y) = points["A"], points["B"]
    return (*key, a, b, x, y)


def collect(folder, roots, seed):
    rev = prior.clean()
    refs = identity(rev)
    kits = verify(roots, refs["builds"])
    meta = prior.environment()
    assert meta["cpu"] == [0]
    meta.update(seed=seed, artifacts=refs)
    folder.mkdir()
    raw = folder / "raw.csv"
    record = folder / "manifest.json"
    with TemporaryDirectory() as work:
        root = Path(work)
        sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", root / "meter"], cwd=HERE, check=True)
        meta["meter"] = stamp((root / "meter").read_bytes())
        paths, replies = prepare(root, kits, refs)
        record.write_text(json.dumps(meta, indent=1) + "\n")
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule(seed):
                writer.writerow(measure(root, kits, paths, replies, key))
        assert meta["meter"] == stamp((root / "meter").read_bytes())
        for name, size_hash in refs["inputs"].items():
            assert stamp((root / name).read_bytes()) == size_hash
    assert kits == verify(roots, refs["builds"]) and sorted(os.sched_getaffinity(0)) == [0]
    assert prior.clean() == rev
    meta["raw"] = stamp(raw.read_bytes())
    record.write_text(json.dumps(meta, indent=1) + "\n")

def read(folder, seed):
    meta = json.loads((folder / "manifest.json").read_text())
    assert set(meta) == set("cpu model system python libc cc seed artifacts meter raw".split())
    assert meta.pop("seed") == seed and meta["cpu"] == [0]
    assert meta["model"] and meta["system"].startswith("Linux-") and "x86_64" in meta["system"]
    assert meta["python"] and len(meta["cc"]) == len(meta["libc"]) == 2
    assert meta["artifacts"] == identity(meta["artifacts"]["revision"])
    prior.check_stamp(meta["meter"])
    raw = folder / "raw.csv"
    assert meta.pop("raw") == stamp(raw.read_bytes())
    groups = {}
    with raw.open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for row, key in zip(reader, schedule(seed), strict=True):
            assert row[:6] == list(map(str, key))
            a, b, x, y = map(int, row[6:])
            assert a > 0 and b > 0 and x >= 0 and y >= 0
            assert row[6:] == list(map(str, (a, b, x, y)))
            groups.setdefault(key[1:-1], []).append((key[-1], a, b, x, y))
    assert len(groups) == 160
    assert all(len(g) == ROUNDS and sum(r[0] == "AB" for r in g) == 64 for g in groups.values())
    return meta, groups


def report(parent, details):
    series = [read(parent / label, seed) for label, seed in SEEDS.items()]
    assert series[0][0] == series[1][0]
    passed = True
    for seed, (_, groups) in zip(SEEDS.values(), series, strict=True):
        cells = {}
        for case, tag in product(CASES, TAGS):
            key = *case, tag
            cells[key] = assess(groups[(*key, "candidate")], groups[(*key, "control")])
        print("seed command name tag", *next(iter(cells.values()))[0], "gate")
        for key, (metrics, gate) in cells.items():
            if details or gate != "pass":
                print(seed, *key, *map(display, metrics.values()), gate)
        for label, valid in (("accepted", True), ("rejected", False)):
            block = [v for k, v in cells.items() if (k[:2] in prior.CASES) == valid]
            good = sum(g == "pass" for _, g in block)
            passed &= good == len(block)
            missing = sum(v for m, _ in block for k, v in m.items() if k.startswith("missing_"))
            print(seed, label, good, "/", len(block), "missing_RSS", missing)
            for col in ("ratio", "AB", "BA", "AA", "AA_AB", "AA_BA", "RSS_ratio",
                        "peak_A", "peak_B", "peak_AA"):
                values = [m[col] for m, _ in block if m.get(col) is not None]
                if values:
                    print(" ", col, display(min(values)), display(max(values)),
                          "outside_5pct", sum(not .95 <= x <= 1.05 for x in values)
                          if col.startswith("AA") else "-")
    print("both series", "pass" if passed else "hold")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--parent", type=Path, default=HERE / "receiver-path/cost")
    p.add_argument("--kits", type=Path, nargs=2)
    p.add_argument("--details", action="store_true")
    args = p.parse_args()
    if not __debug__ or bool(args.new) != bool(args.kits):
        p.error("keep assertions, pair --new with --kits OLD NEW")
    if args.new:
        args.new.mkdir()
        roots = [r.resolve() for r in args.kits]
        for label, seed in SEEDS.items():
            collect(args.new / label, roots, seed)
    report(args.new or args.parent, args.details)
