"""Private, paired Node layout study. No edits to the source compiler."""

from argparse import ArgumentParser
from collections import Counter
import csv
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
import shutil
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import host
import tree_time as tree
import whole_host

HERE = Path(__file__).resolve().parent
BASE = ("python", "gcc", "clang")
LAYOUTS = ("dict", "slots")
KEYS = tuple(k + "-" + layout for k in BASE for layout in LAYOUTS)
LARGE = ("program", "emit")
START = {"empty": ["-c", "pass"], "import": ["-c", "import nova01"],
         "check": ["nova01.py", "--library", "--check", "sample.nova"]}
SEED = 2721
HEADER = "order round key command ns".split()
OLD = "@dataclass\nclass Node:\n"
NEW = "@dataclass(slots=True)\nclass Node:\n"
B4_SOURCE = "8f308e73aca5901fa4474157d26d6c111a52604f"


def digest(data):
    return sha256(data).hexdigest()


@cache
def measured_generator(*, locals_only=False):
    # Reuse the same input bytes across the latency studies, including
    # the shorter local_check module added in the direct-copies series.
    return tree.historical_emitter(B4_SOURCE, locals_only=locals_only)


def sources():
    original = json.loads((HERE / "installed-results/host.json").read_text())["docs"]
    samples = tree.inputs(tree.WITH_INSTALLED, emitter=measured_generator())
    texts = {k: v.encode() for k, v in samples.items()}
    assert list(texts) == list(original) and len(texts) == 12
    for name, data in texts.items():
        doc = original[name]
        assert len(data) == doc["size"] and digest(data) == doc["source"]
    return texts, original


def corpus():
    with (HERE / "diagnostic-results/refs-corpus.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({row["blob"] for row in rows}) == 120
    data = [sp.check_output(["git", "-C", HERE, "cat-file", "blob", row["blob"]]) for row in rows]
    assert all(len(s) == int(r["bytes"]) for s, r in zip(data, rows, strict=True))
    return rows, json.dumps([b.decode() for b in data]).encode()


def hashes(folder):
    return {str(p.relative_to(folder)): digest(p.read_bytes()) for p in sorted(folder.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def compare(before, after):
    path = "syntax01.py"
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == {path}


def install(root):
    builds = {}
    for key in BASE:
        base, slots = (root / (key + "-" + t) for t in LAYOUTS)
        start = perf_counter_ns()
        if key == "python":
            host.build(base, None)
        else:
            whole_host.build(base, key)
        ns = perf_counter_ns() - start
        shutil.copyfile(HERE / "tree_hot.py", base / "hot.py")
        shutil.copyfile(HERE / "node_child.py", base / "node_child.py")
        shutil.copytree(base, slots)
        source = (base / "syntax01.py").read_text()
        assert source.count(OLD) == 1
        (slots / "syntax01.py").write_text(source.replace(OLD, NEW))
        left, right = hashes(base), hashes(slots)
        compare(left, right)
        try:
            compare(left, {**right, "nova01.py": "changed"})
        except AssertionError:
            pass
        else:
            raise AssertionError("missed unrelated driver edit")
        builds[key] = dict(build_ns=ns, files=left, slotted=right["syntax01.py"])
    return builds


def child(root, key, mode, data):
    p = sp.run([sys.executable, "-S", "node_child.py", key.split("-")[1], mode],
               cwd=root / key, input=data, capture_output=True, timeout=90)
    assert p.returncode == 0 and not p.stderr, (key, p.stderr[-500:])
    return p.stdout


def check(root, texts):
    rows, data = corpus()
    docs = {}
    for key in KEYS:
        raw = child(root, key, "check", data)
        parsed = [line.split() for line in raw.decode().splitlines()]
        assert len(parsed) == len(rows) and all(len(row) == 3 for row in parsed)
        if key.startswith("python-"):
            assert [v[1] for v in parsed] == [r["compiler"] for r in rows]
        base = key.split("-")[0]
        if base not in docs:
            docs[base] = parsed
        assert parsed == docs[base]
        print("checked", key, digest(raw), dict(Counter(v[1] for v in parsed)), flush=True)
    stats = {}
    for name in LARGE:
        results = stats[name] = {}
        for key in KEYS:
            results[key] = [list(map(int, child(root, key, "allocation", texts[name]).split()))
                            for _ in range(3)]
            print("allocation", name, key, results[key], flush=True)
    return docs, stats


def schedule(rounds):
    for order in ("ab", "ba"):
        rng = Random(SEED)
        for turn in range(rounds):
            batch = [(key, cmd) for key in KEYS for cmd in START]
            rng.shuffle(batch)
            for key, cmd in batch if order == "ab" else reversed(batch):
                yield order, turn, key, cmd


def cost(root, key, cmd):
    args = [sys.executable, "-S", *START[cmd]]
    folder = root / key
    start = perf_counter_ns()
    p = sp.run(args, cwd=folder, capture_output=True, timeout=60)
    ns = perf_counter_ns() - start
    assert p.returncode == 0 and not p.stdout and not p.stderr and ns > 0
    return ns


def startup(root, save, sample, rounds):
    for key in KEYS:
        (root / key / "sample.nova").write_bytes(sample)
        for cmd in START:
            cost(root, key, cmd)
    with (save / "start.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        for order, turn, key, cmd in schedule(rounds):
            writer.writerow((order, turn, key, cmd, cost(root, key, cmd)))


def paired(root, save, texts, original, rounds):
    for key in KEYS:
        folder = root / key
        tree.ht.instrument(folder / "nova01.py")
        shutil.copyfile(HERE / "tree_hot.py", folder / "hot.py")
        for name, data in texts.items():
            (folder / "sample.nova").write_bytes(data)
            for stage in ("hot", "cli"):
                row = tree.measure(folder, stage, name, len(data))
                assert row[3] == original[name][stage], (key, stage, name, row)
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(tree.FIELDS)
        last = None
        for stage, order, turn, name, key in tree.ht.schedule(texts, rounds, KEYS):
            if last != (stage, order, turn):
                last = stage, order, turn
                print(*last, flush=True)
                out.flush()
            folder = root / key
            (folder / "sample.nova").write_bytes(texts[name])
            row = tree.measure(folder, stage, name, len(texts[name]))
            assert row[3] == original[name][stage]
            writer.writerow((stage, order, turn, name, key, *row))


def run(root, save, rounds, only):
    assert os.environ.get("PYTHONHASHSEED") == "0"
    texts, original = sources()
    builds = install(root)
    files, allocations = check(root, texts)
    if only:
        return
    assert os.sched_getaffinity(0) == {0}
    assert not save.exists()
    save.mkdir()
    git = ["git", "-C", HERE, "rev-parse", "HEAD"]
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                versions=[sp.check_output([cc, "--version"], text=True).splitlines()[0]
                          for cc in BASE[1:]], builds=builds,
                revision=sp.check_output(git, text=True).strip(), docs=original,
                seed=tree.ht.SEED, start_seed=SEED, rounds=rounds, start_rounds=rounds * 2,
                files=files, allocations=allocations)
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    print("startup", flush=True)
    startup(root, save, texts["small"], rounds * 2)
    print("paired", flush=True)
    paired(root, save, texts, original, rounds)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--new", type=Path)
    opt.add_argument("--small", action="store_true")
    args = opt.parse_args()
    if args.check and args.small:
        opt.error("--small is for a trial run with --new")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.new, 1 if args.small else tree.ROUNDS, args.check)
