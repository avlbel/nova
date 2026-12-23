"""Run or replay both sealed native series. Keep the executable bytes out of Git."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import matrix as m

SEEDS = (230801, 230802)
FIELDS = "cc task sha pair reverse ref_ns work_ns checksum peak_kib".split()


def order(keys, seed):
    keys = list(keys)
    random.Random(seed).shuffle(keys)
    return keys


def read(path, fields):
    with path.open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == fields
        return list(reader)


def new(folder, b4=False):
    assert os.sched_getaffinity(0) == {0}
    assert "LLVM-19" in os.environ["NOVA_LLVM_LIB"]
    folder.mkdir()
    host = {
        "system": platform.platform(),
        "core": 0,
        "seeds": SEEDS,
        "llvm": Path(os.environ["NOVA_LLVM_LIB"]).name,
        "model": next(
            s.split(":")[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
    }
    for cmd in ["gcc", "g++", "clang", "clang++", "goose", "rustc"]:
        host[cmd] = sp.check_output(
            [cmd, "--version"], text=True, stderr=sp.STDOUT
        ).splitlines()[0]
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if b4:
            base = m.CLI.parent / "bootstrap"
            tool = root / "emit"
            start = perf_counter_ns()
            sp.run(
                [sys.executable, "-S", base / "arithmetic_host.py", tool, "--loops"],
                check=True,
                timeout=120,
            )
            host["b4_build_ns"] = perf_counter_ns() - start
            host["b4_size"] = tool.stat().st_size
            host["b4_sha"] = sha256(tool.read_bytes()).hexdigest()
            host["revision"] = sp.check_output(
                ["git", "-C", base, "rev-parse", "HEAD"], text=True
            ).strip()
            preamble = (base / "emit_runtime.h").read_bytes() + (
                base / "arithmetic_runtime.h"
            ).read_bytes()
            (root / "preamble.h").write_bytes(preamble)
            host["preamble_sha"] = sha256(preamble).hexdigest()
        (folder / "host.json").write_text(json.dumps(host, indent=2) + "\n")
        seen = m.prepare(root, folder / "build.csv", b4)
        for seed in SEEDS:
            with (folder / f"{seed}.csv").open("x") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(FIELDS)
                for key in order(seen, seed):
                    exe = seen[key]
                    assert sha256(exe.read_bytes()).hexdigest() == key[-1]
                    raw = sp.check_output(
                        ["sh", "-c", '"$1" "$2"; exit $?', "_", exe, str(seed)],
                        text=True,
                        timeout=90,
                    )
                    *pairs, last = raw.splitlines()
                    assert len(pairs) == 48
                    total, rss = map(int, last.split())
                    for i, pair in enumerate(pairs):
                        w.writerow([*key, i, *pair.split(), total, rss])
                    f.flush()
                    print("timed", seed, key[0], key[1], key[2][:9], flush=True)


def audit(folder, b4=False):
    host = json.loads((folder / "host.json").read_text())
    assert host["seeds"] == list(SEEDS) and host["core"] == 0
    assert b4 == ("b4_sha" in host)
    if b4:
        assert host["b4_build_ns"] > 0 and host["b4_size"] > 0
        assert len(host["b4_sha"]) == len(host["preamble_sha"]) == 64
        print("b4", host["revision"], host["b4_build_ns"], host["b4_size"])
    builds = read(folder / "build.csv", m.FIELDS)
    assert [(r["cc"], r["task"], r["mode"]) for r in builds] == m.matrix(b4)
    seen = {}

    def group(r):
        return r["cc"], r["task"], r["sha"]

    docs = m.inputs()
    for r in builds:
        assert all(
            float(r[k]) > 0 for k in ("size", "code_ms", "link_ms", "symbol_bytes")
        )
        assert int(r["position"], 16) > 0 and int(r["size"]) > int(r["symbol_bytes"])
        assert len(r["sha"]) == 64
        t, mode = r["task"], r["mode"]
        if mode.startswith(("llvm-", "c11-", "b4-")):
            src = docs[t, mode.split("-")[1]].encode()
        else:
            src = {
                "cpp": m.HERE / "work.cpp",
                "rust": m.HERE / "work.rs",
                "goose": m.HERE / (t + ".goose"),
                "control": m.REF,
            }[mode].read_bytes()
        assert sha256(src).hexdigest() == r["source_sha"]
        seen.setdefault(group(r), []).append(mode)
    print("verified", len(builds), "unique", len(seen))
    gates = {}
    for seed in SEEDS:
        samples = read(folder / f"{seed}.csv", FIELDS)
        assert len(samples) == len(seen) * 48
        for i, k in enumerate(order(seen, seed)):
            chunk = samples[48 * i : 48 * i + 48]
            checksum = sum(m.judge.expected(k[1]))
            values = [[], []]
            for j, r in enumerate(chunk):
                assert (
                    group(r) == k and int(r["pair"]) == j and int(r["reverse"]) == j % 2
                )
                assert (
                    int(r["checksum"]) == checksum
                    and 0 < int(r["ref_ns"])
                    and 0 < int(r["work_ns"])
                )
                values[j % 2].append(int(r["work_ns"]) / int(r["ref_ns"]))
            (peak,) = {int(r["peak_kib"]) for r in chunk}
            assert peak > 0
            stats = [quantiles(v, method="inclusive") for v in values]
            limit = max(map(median, values)) if peak <= 32768 else float("inf")
            print(
                "pairs",
                seed,
                k[0],
                k[1],
                ",".join(seen[k]),
                peak,
                *(" ".join(f"{z:.4f}" for z in a) for a in stats),
            )
            for mode in seen[k]:
                gates[seed, k[0], k[1], mode] = limit
    for cc in m.TOOLS:
        for mode in m.modes(b4):
            row = [max(gates[seed, cc, t, mode] for seed in SEEDS) for t in m.TASKS]
            subset = [r for r in builds if r["cc"] == cc and r["mode"] == mode]
            print(
                "summary",
                cc,
                mode,
                *[f"{a:.4f}" for a in row],
                sum(a <= 1.1 for a in row),
                round(
                    median(float(r["code_ms"]) + float(r["link_ms"]) for r in subset), 2
                ),
                median(int(r["size"]) for r in subset),
                median(int(r["symbol_bytes"]) for r in subset),
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--b4", action="store_true")
    args = opt.parse_args()
    if args.new:
        new(args.new, args.b4)
    audit(args.new or args.match, args.b4)
