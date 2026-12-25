"""Paired latency and peak RSS for B4 type facts. Linux, no retry."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

import guard_time
import node_study
import snapshot_cli as cli
import snapshot_ref as ref

ROUNDS, SEED = 128, 2781
GROUPS = {"base": (0, 12), "six": (12, 18), "outside": (18, 20), "generated": (20, 36)}
HEADER = "order round name key ns kib answer".split()
METER = cli.HERE / "driver_meter.c"


def wide(n):
    terms = " && ".join(f"let v{i}=a[h]" for i in range(n))
    return ref.example("if " + terms + "{return v0.cost}")


def inputs():
    texts = guard_time.inputs()
    for size in (16, 512):
        for kind in ("empty", "lookup", "borrow", "calls", "wrong", "wide", "alias", "late"):
            n = 128 if size == 512 and kind == "wide" else size
            if kind == "alias":
                text = ref.chain(n)
            elif kind == "wide":
                text = wide(n)
            else:
                setup = "let s=a\n"
                condition = "if let x=s[h]{return x.cost}"
                if kind == "empty":
                    condition = "if flag{return 0}"
                if kind == "borrow":
                    setup = "var jobs=Store<Job>(2)\nlet s=&jobs\n"
                if kind == "calls":
                    setup = "let s=make(3)\n"
                if kind == "late":
                    setup = ""
                    condition = "if flag{return 0}"
                tail = {"wrong": "if let bad=s[q]{return bad.cost}",
                        "late": "if let last=a[h]{return last.cost}"}.get(kind, "")
                text = ref.example(setup + (condition + "\n") * n + tail)
            texts[kind + str(n)] = text.encode()
    assert len(set(texts.values())) == len(texts) == 36
    return texts


def schedule(texts, rounds):
    for order in ("ab", "ba"):
        rng = Random(SEED)
        for turn in range(rounds):
            names = list(texts)
            rng.shuffle(names)
            for name in names:
                keys = list(cli.KEYS)
                rng.shuffle(keys)
                for key in keys if order == "ab" else reversed(keys):
                    yield order, turn, name, key


def measure(root, key, env, data):
    folder = root / key
    (folder / "sample.nova").write_bytes(data)
    cmd = [root / "meter", root / "point", sys.executable, "-S", "nova01.py",
           "--library", "--check", "--diagnostics=json", "sample.nova"]
    p = sp.run(cmd, cwd=folder, env=env, capture_output=True, timeout=60)
    assert p.returncode in (0, 1) and not p.stdout, (key, p.stderr[-500:])
    code = json.loads(p.stderr)["code"] if p.returncode else "ok"
    reply = (code, p.returncode, p.stdout, p.stderr)
    ns, kib = map(int, (root / "point").read_text().split())
    assert ns > 0 and kib > 0
    return reply, ns, kib


def verify(replies, name):
    assert tuple(replies) == cli.KEYS
    ref = guard_time.pack(replies["python"])
    assert ref[0] != "E_B4"
    if name in guard_time.SIX:
        assert ref[0] == "ok"
    control = guard_time.pack(replies[cli.OLD[0]])
    if name in guard_time.OUTSIDE:
        assert control[0] == "E_B4"
    else:
        assert control == ref, (name, ref, control)
    for key in (*cli.OLD, *cli.NEW):
        assert guard_time.pack(replies[key]) == control, (name, key)
    return {key: cli.signature(guard_time.pack(row))[:16] for key, row in replies.items()}


def run(root, save, rounds, *, corpus=inputs, install=cli.install):
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    assert not save.exists()
    sp.run(["gcc", "-O2", "-std=c11", METER, "-o", root / "meter"], check=True)
    envs = install(root, cli.KEYS)
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    texts, docs = corpus(), {}
    for name, data in texts.items():
        answers = {}
        for key in cli.KEYS:
            reply, _, _ = measure(root, key, envs[key], data)
            answers[key] = guard_time.unpack(reply)
        verify(answers, name)
        docs[name] = dict(size=len(data), sha256=sha256(data).hexdigest(), answers=answers)
    versions = [sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in ("gcc", "clang")]
    git = ["git", "-C", cli.HERE, "rev-parse", "HEAD"]
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                versions=versions, builds=builds, revision=sp.check_output(git, text=True).strip(),
                meter=sha256(METER.read_bytes()).hexdigest(), seed=SEED, rounds=rounds, docs=docs)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for order, turn, name, key in schedule(texts, rounds):
            if last != (order, turn):
                last = order, turn
                out.flush()
                print(*last, flush=True)
            reply, ns, kib = measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(reply) == docs[name]["answers"][key], (name, key)
            writer.writerow((order, turn, name, key, ns, kib, cli.signature(reply)[:16]))


def read(save, rounds, *, corpus=inputs):
    texts = corpus()
    meta = json.loads((save / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["seed"] == SEED and meta["rounds"] == rounds
    assert meta["meter"] == sha256(METER.read_bytes()).hexdigest()
    assert list(meta["docs"]) == list(texts) and tuple(meta["builds"]) == cli.KEYS
    for key, files in meta["builds"].items():
        assert "nova01.py" in files
        assert all(len(bytes.fromhex(value)) == 32 for value in files.values())
        if key != "python":
            group = cli.NEW if key in cli.NEW else cli.OLD
            assert files["parser.c"] == meta["builds"][group[0]]["parser.c"]
            assert files["bootstrap.c"] == meta["builds"][cli.OLD[0]]["bootstrap.c"]
    assert meta["builds"][cli.OLD[0]]["parser.c"] != meta["builds"][cli.NEW[0]]["parser.c"]
    expected = {}
    for name, data in texts.items():
        doc = meta["docs"][name]
        assert doc["size"] == len(data) and doc["sha256"] == sha256(data).hexdigest()
        expected[name] = verify(doc["answers"], name)
    points = {}
    with (save / "run.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == HEADER
        for event, row in zip(schedule(texts, rounds), rows, strict=True):
            order, turn, name, key, ns, kib, digest = row
            assert event == (order, int(turn), name, key) and event not in points
            assert digest == expected[name][key] and int(ns) > 0 and int(kib) > 0
            points[event] = int(ns), int(kib)
    return list(texts), points


def report(save, rounds, *, corpus=inputs, groups=GROUPS):
    texts, points = read(save, rounds, corpus=corpus)
    print("counts", len(points), len(texts), rounds)
    misses = []
    for order in ("ab", "ba"):
        for old, new in zip(cli.OLD, cli.NEW, strict=True):
            for j, field in enumerate(("time", "rss")):
                for group, (start, end) in groups.items():
                    ratios, controls = [], []
                    for name in texts[start:end]:
                        rows = [{key: points[order, turn, name, key][j] for key in ("python", old, new)}
                                for turn in range(rounds)]
                        ratio = median(row[new] / row[old] for row in rows)
                        ratios.append(ratio)
                        controls.append(median(row[new] / row["python"] for row in rows))
                        if ratio > 1.10:
                            misses.append((order, new, field, name, ratio))
                    if median(ratios) > 1.05:
                        misses.append((order, new, field, group, median(ratios)))
                    control = "-" if group == "outside" else f"{median(controls):.5f}"
                    print(order, new, field, group, f"{median(ratios):.5f}",
                          f"{min(ratios):.5f}", f"{max(ratios):.5f}", control)
    print("exceeded", len(misses))
    for row in misses:
        print(*row)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    count = 1 if args.pilot else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, count)
    report(args.new or args.match, count)
