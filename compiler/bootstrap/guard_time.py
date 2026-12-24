"""End-to-end check, including the cost of an external E_B4 retry."""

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

import guard_cases as cases
import guard_cli as cli
import node_study

SEED, ROUNDS = 2741, 32
SIX = tuple(Path(p).stem for p in cases.SIX)
OUTSIDE = ("outside-if", "outside-while")
HEADER = "order round name key first_ns retry_ns first final".split()


def inputs():
    base, _ = node_study.sources()
    fixed = {row["path"]: source.encode() for row, source in cases.files()
             if row["path"] in cases.SIX}
    new = {name: fixed[p] for name, p in zip(SIX, cases.SIX, strict=True)}
    excluded = list(cases.excluded())
    result = {**base, **new, OUTSIDE[0]: excluded[0].encode(), OUTSIDE[1]: excluded[-1].encode()}
    assert len(result) == len(set(result.values())) == 20
    return result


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


def retry(name, key):
    return ((name in SIX and key in cli.OLD) or
            (name in OUTSIDE and key != "python"))


def attempt(root, envs, source, key):
    def invoke(variant):
        folder = root / variant
        (folder / "sample.nova").write_bytes(source)
        return cli.execute(folder, env=envs[variant])
    first, a = invoke(key)
    second, b = invoke("python") if a[0] == "E_B4" else (0, a)
    return first, second, a, b


def unpack(info):
    code, status, out, err = info
    return [code, status, out.decode(), err.decode()]


def pack(info):
    code, status, out, err = info
    assert not out and status == int(code != "ok") and bool(err) == bool(status)
    if status:
        data = json.loads(err)
        assert data["source"] == "sample.nova" and data["code"] == code and code.startswith("E_")
    return code, status, out.encode(), err.encode()


def run(root, save, rounds):
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    assert not save.exists()
    texts = inputs()
    envs = cli.install(root, cli.KEYS)
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    expected = {}
    docs = {}
    for name, data in texts.items():
        answers = {}
        for key in cli.KEYS:
            _, ns, a, b = attempt(root, envs, data, key)
            assert bool(ns) == retry(name, key)
            expected[name, key] = a, b
            assert b == expected[name, "python"][0] and b[0] != "E_B4", (name, key, b)
            answers[key] = unpack(a)
        docs[name] = dict(size=len(data), sha256=sha256(data).hexdigest(), answers=answers)
    versions = [sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in cli.CC]
    git = ["git", "-C", cli.HERE, "rev-parse", "HEAD"]
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                versions=versions, builds=builds, revision=sp.check_output(git, text=True).strip(),
                seed=SEED, rounds=rounds, docs=docs)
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
            first, second, a, b = attempt(root, envs, texts[name], key)
            assert (a, b) == expected[name, key] and bool(second) == retry(name, key)
            writer.writerow((order, turn, name, key, first, second, cli.signature(a), cli.signature(b)))


def read(save, rounds):
    texts = inputs()
    meta = json.loads((save / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["seed"] == SEED and meta["rounds"] == rounds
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
        replies = doc["answers"]
        assert tuple(replies) == cli.KEYS
        b = pack(replies["python"])
        assert b[0] != "E_B4"
        if name in SIX:
            assert b[0] == "ok"
        for key in cli.KEYS:
            a = pack(replies[key])
            if retry(name, key):
                assert a[0] == "E_B4"
            else:
                assert a == b
            expected[name, key] = cli.signature(a), cli.signature(b)
        for left, right in (cli.OLD, cli.NEW):
            assert replies[left] == replies[right]
    times = {}
    with (save / "run.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == HEADER
        for event, row in zip(schedule(texts, rounds), rows, strict=True):
            order, turn, name, key, first, second, a, b = row
            assert event == (order, int(turn), name, key) and event not in times
            assert (a, b) == expected[name, key]
            assert int(first) > 0 and int(second) >= 0 and bool(int(second)) == retry(name, key)
            times[event] = int(first), int(second)
    return texts, times


def report(save, rounds):
    texts, times = read(save, rounds)
    print("counts", len(times), sum(bool(s) for _, s in times.values()))
    slow, misses = set(), []
    for order in ("ab", "ba"):
        for cc, old, new in zip(cli.CC, cli.OLD, cli.NEW, strict=True):
            base = []
            for name in texts:
                def series(key):
                    return [sum(times[order, turn, name, key]) for turn in range(rounds)]
                p, a, b = (series(k) for k in ("python", old, new))
                ratio, full = [median(x / y for x, y in zip(b, ref, strict=True)) for ref in (a, p)]
                print("case", order, cc, name, *(round(median(t) / 1e6, 4) for t in (p, a, b)),
                      round(ratio, 5), round(full, 5))
                if ratio > 1.10:
                    slow.add((order, cc, name))
                if name in SIX:
                    if ratio > 0.90:
                        misses.append((order, cc, name))
                elif name not in OUTSIDE:
                    base.append(ratio)
            assert len(base) == 12
            print("base", order, cc, round(median(base), 5))
            if median(base) > 1.10:
                misses.append((order, cc, "base"))
    both = [(cc, name) for cc in cli.CC for name in texts
            if all((order, cc, name) in slow for order in ("ab", "ba"))]
    print("outliers", sorted(slow))
    print("misses", misses, "both", both)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--trial", action="store_true")
    args = opt.parse_args()
    rounds = 1 if args.trial else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, rounds)
    report(args.new or args.match, rounds)
