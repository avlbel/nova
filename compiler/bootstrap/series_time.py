"""Price of a complete bounded sequence including response verification."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

import series_run as lab

SEED, ROUNDS = 2751, 32
HEADER = "order round group key variant ns size digest".split()


def schedule(rounds, variants):
    for order in ("ab", "ba"):
        rng = Random(SEED)
        for turn in range(rounds):
            groups = [(g, k) for g in lab.TIMED for k in lab.KEYS]
            rng.shuffle(groups)
            for group, key in groups:
                commands = list(variants)
                rng.shuffle(commands)
                for variant in commands if order == "ab" else reversed(commands):
                    yield order, turn, group, key, variant


def builds(files):
    assert tuple(files) == lab.KEYS
    for key in lab.KEYS:
        entries = files[key]
        for name in ("series.py", "collect.py", "nova01.py"):
            assert entries[name] == files["python"][name]
        assert all(len(bytes.fromhex(value)) == 32 for value in entries.values())
    assert files[lab.KEYS[1]]["parser.c"] == files[lab.KEYS[2]]["parser.c"]


def check_memory(doc):
    builds(doc["builds"])
    assert doc["inputs"] == {k: sha256(v).hexdigest() for k, v in lab.sources().items()}
    assert tuple(doc["responses"]) == tuple(doc["sizes"]) == tuple(doc["peaks"]) == tuple(lab.GROUPS)
    variants = tuple(doc["sizes"]["one"])
    assert variants in (lab.VARIANTS, lab.VARIANTS[:2])
    for g, (_, names) in lab.GROUPS.items():
        sizes = doc["sizes"][g]
        assert tuple(sizes) == variants and all(type(n) is int and n >= 0 for n in sizes.values())
        assert sizes["single"] < sizes["batch"] == sizes.get("collect", sizes["batch"])
        assert len(bytes.fromhex(doc["responses"][g])) == 32
        assert tuple(doc["peaks"][g]) == lab.KEYS
        for key in lab.KEYS:
            peaks = doc["peaks"][g][key]
            assert tuple(peaks) == variants
            for v, triples in peaks.items():
                assert len(triples) == 3
                for run in triples:
                    assert len(run) == (len(names) if v == "single" else 1)
                    assert all(type(sample) is int and sample > 0 for sample in run)
    assert ("collect" in variants) == any(v > 1.25 for _, _, v in lab.ratios(doc["peaks"], "batch"))
    return variants


def run(root, save, memory, rounds):
    assert not save.exists()
    doc = json.loads(memory.read_text())
    variants = check_memory(doc)
    envs, inputs, files = lab.prepare(root, False)
    assert inputs == doc["inputs"]
    builds(files)
    for key in lab.KEYS:
        diff = {name for name, value in files[key].items() if doc["builds"][key][name] != value}
        assert diff == {"series.py", "collect.py", "nova01.py"}, diff
    refs, sizes = lab.warm(root, envs, lab.TIMED, variants, False)
    for g in lab.TIMED:
        assert sizes[g] == doc["sizes"][g] and lab.digest(refs[g]) == doc["responses"][g]
    version = [sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in lab.check.cli.CC]
    git = ["git", "-C", lab.check.HERE, "rev-parse", "HEAD"]
    meta = dict(cpu=[0], seed=SEED, rounds=rounds, versions=version, platform=platform.platform(),
                python=sys.version.split()[0], revision=sp.check_output(git, text=True).strip(),
                builds=files, memory=doc)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        last = None
        for event in schedule(rounds, variants):
            if last != event[:2]:
                last = event[:2]
                out.flush()
                print(*last, flush=True)
            _, _, g, key, variant = event
            rows, ns, size, rss = lab.measure(root / key, envs[key], g, variant, False, refs[g])
            assert not rss and ns > 0 and size == sizes[g][variant]
            writer.writerow((*event, ns, size, lab.digest(rows)))


def report(save, rounds):
    meta = json.loads((save / "host.json").read_text())
    assert (meta["cpu"], meta["seed"], meta["rounds"]) == ([0], SEED, rounds)
    builds(meta["builds"])
    doc = meta["memory"]
    variants = check_memory(doc)
    times = {}
    processes = 0
    with (save / "run.csv").open() as f:
        rows = csv.reader(f)
        assert next(rows) == HEADER
        for event, row in zip(schedule(rounds, variants), rows, strict=True):
            order, turn, group, key, variant, ns, size, digest = row
            assert event == (order, int(turn), group, key, variant) and event not in times
            assert int(ns) > 0 and int(size) == doc["sizes"][group][variant]
            assert digest == doc["responses"][group]
            times[event] = int(ns)
            processes += len(lab.GROUPS[group][1]) if variant == "single" else 1
    print("counts", len(times), processes)
    for g in lab.GROUPS:
        print("bytes", g, doc["sizes"][g])
    for variant in variants[1:]:
        misses = []
        for g, key, ratio in lab.ratios(doc["peaks"], variant):
            print("peak", variant, g, key, round(ratio, 5))
            if ratio > 1.25:
                misses.append(("peak", g, key))
        for order in ("ab", "ba"):
            for key in lab.KEYS:
                for g in lab.TIMED:
                    a, b = [[times[order, t, g, key, k] for t in range(rounds)]
                            for k in ("single", variant)]
                    ratio = median(y / x for x, y in zip(a, b, strict=True))
                    print("case", variant, order, key, g, round(median(a) / 1e6, 4),
                          round(median(b) / 1e6, 4), round(ratio, 5))
                    if g != "one" and ratio > 0.85:
                        misses.append((order, g, key))
        print("misses", variant, misses)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--memory", type=Path)
    opt.add_argument("--trial", action="store_true")
    args = opt.parse_args()
    if bool(args.new) != bool(args.memory):
        opt.error("--new requires --memory, --match reads the saved copy")
    rounds = 1 if args.trial else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, args.memory, rounds)
    report(args.new or args.match, rounds)
