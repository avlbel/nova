"""Time the same paired ABI on two placements, two input orders, three contrasts."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from pathlib import Path
import os
from statistics import median, quantiles
import subprocess as sp
import tempfile
from time import perf_counter_ns as now

from validate import NATIVE, checks, emit, matrix, text, write_object
import series

SEEDS = (231013, 231017)
BUILD = "cc task backend mode pad source sha pos ref symbol size proof_ns code_ns link_ns".split()
PAIRS = "sha pair rev ref_ns work_ns checksum peak_kib".split()
FLAGS = ["-O3", "-std=c11", "-fPIC"]
MODES = ("old-c", "new-c", "new-old")


def tasks():
    docs = matrix.inputs()
    for name in matrix.SOURCES:
        yield (
            name,
            docs["A", name],
            matrix.REF.read_text(),
            bytes(matrix.judge.expected("A")),
        )
    for name, d, m, k, s, flip in (
        ("digits", 16, 16, 3, 0, False),
        ("mixed", 3, 5, 7, 11, True),
    ):
        src = text(div=d, mod=m, increment=k, initial=s, flip=flip)
        ref = f"""#include <stddef.h>
#include <stdbool.h>
size_t ref(size_t p,size_t n,bool f){{
    size_t s={s};
    for(size_t i=0;i<n;++i,p/={d}) if(p%{m}) s+=f?{k}:1;
    return s;
}}
"""
        expected = bytes(
            s + sum((k if f else 1) for i in range(n) if (x // d**i) % m)
            for n in range(6)
            for x in range(8**n)
            for f in range(2)
        )
        yield name, src, ref, expected


def execute(*args):
    return sp.check_output(args, timeout=90)


def symbol(exe, name):
    (row,) = [
        x.split()
        for x in execute("nm", "-S", exe).decode().splitlines()
        if x.endswith(" " + name)
    ]
    return int(row[0], 16), int(row[1], 16)


def proof_time(src, analyze=emit.shrinking, count=2):
    ir = emit.ir01.checked_graphs(src, library=True)["apply"]
    samples = []
    for _ in range(21):
        t = now()
        for _ in range(100):
            proof = analyze(ir)
        samples.append((now() - t) // 100)
    assert len(proof) == count
    return median(samples)


def prepare(root, writer, inputs, analyze, checker, count):
    apps = {}
    for task, src, ref, expected in inputs():
        timings = proof_time(src, analyze, count)
        (root / "ref.c").write_text(ref)
        for backend, versions in checker(src, count).items():
            for cc in matrix.TOOLS:

                def build(src, obj):
                    execute(cc, *FLAGS, "-DTASK=1", "-c", root / src, "-o", root / obj)

                build("ref.c", "c.o")
                times = {}
                for name, version in zip(("old", "new"), versions):
                    obj = root / (name + ".o")
                    (root / "work.c").write_text(version)
                    t = now()
                    if backend == "c11":
                        build("work.c", obj)
                    else:
                        write_object(version, obj)
                    times[name] = now() - t
                execute(
                    "objcopy",
                    "--redefine-sym",
                    "fn_apply=ref",
                    root / "old.o",
                    root / "copy.o",
                )
                for mode in MODES:
                    candidate, baseline = mode.split("-")
                    for pad in (0, 64):
                        extra = []
                        if pad:
                            (root / "pad.S").write_text(
                                '.text\n.fill 64,1,0x90\n.section .note.GNU-stack,"",@progbits\n'
                            )
                            execute(cc, "-c", root / "pad.S", "-o", root / "pad.o")
                            extra = [root / "pad.o"]
                        exe = root / "test"
                        t = now()
                        execute(
                            cc,
                            *FLAGS,
                            NATIVE / "paired.c",
                            root / ("copy.o" if baseline == "old" else "c.o"),
                            *extra,
                            root / (candidate + ".o"),
                            "-lm",
                            "-ldl",
                            "-lpthread",
                            "-o",
                            exe,
                        )
                        link = now() - t
                        pos, size = symbol(exe, "fn_apply")
                        comp = symbol(exe, "ref")[0]
                        assert execute(exe) == expected
                        sha = sha256(exe.read_bytes()).hexdigest()
                        writer.writerow(
                            [
                                cc,
                                task,
                                backend,
                                mode,
                                pad,
                                sha256(src.encode()).hexdigest(),
                                sha,
                                pos,
                                comp,
                                size,
                                exe.stat().st_size,
                                timings,
                                times[candidate],
                                link,
                            ]
                        )
                        if sha not in apps:
                            apps[sha] = root / sha
                            exe.rename(apps[sha])
        print("built", task, len(apps), flush=True)
    return apps


def run(
    folder, inputs=tasks, seeds=SEEDS, analyze=emit.shrinking, checker=checks, count=2
):
    assert os.sched_getaffinity(0) == {0} and "LLVM-19" in os.environ["NOVA_LLVM_LIB"]
    folder.mkdir()
    with tempfile.TemporaryDirectory() as work:
        with (folder / "build.csv").open("x") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(BUILD)
            apps = prepare(Path(work), w, inputs, analyze, checker, count)
        for seed in seeds:
            with (folder / f"{seed}.csv").open("x") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(PAIRS)
                for i, sha in enumerate(series.order(apps, seed)):
                    assert sha256(apps[sha].read_bytes()).hexdigest() == sha
                    *pairs, last = (
                        execute(
                            "sh", "-c", '"$1" "$2"; exit $?', "_", apps[sha], str(seed)
                        )
                        .decode()
                        .splitlines()
                    )
                    assert len(pairs) == 48
                    for j, line in enumerate(pairs):
                        w.writerow([sha, j, *line.split(), *last.split()])
                    f.flush()
                    print("timed", seed, i, sha[:10], flush=True)


def audit(folder, inputs=tasks, seeds=SEEDS):
    builds = series.read(folder / "build.csv", BUILD)
    docs = {k: (sha256(s.encode()).hexdigest(), sum(v)) for k, s, _, v in inputs()}
    step = int(builds[1]["pad"])
    assert step in (16, 64)
    shifts = []
    keys = [
        (cc, t, b, m, str(p))
        for t in docs
        for b in ("c11", "llvm")
        for cc in matrix.TOOLS
        for m in MODES
        for p in (0, step)
    ]
    assert [tuple(r[k] for k in BUILD[:5]) for r in builds] == keys
    sums = {}
    for i, r in enumerate(builds):
        digest, total = docs[r["task"]]
        assert digest == r["source"] and len(r["sha"]) == 64
        assert all(int(r[k]) > 0 for k in BUILD[7:])
        assert sums.setdefault(r["sha"], total) == total
        if i % 2:
            assert r["ref"] == builds[i - 1]["ref"]
            shifts.append(int(r["pos"]) - int(builds[i - 1]["pos"]))
    if step == 64:
        assert set(shifts) == {64}
    else:
        assert sorted(shifts) == [0] * 3 + [16] * 67 + [64] * 2
        print("pilot: 3 unchanged positions, 67 +16, 2 +64")
    print("verified", len(keys), len(sums), len(sums) * 96)
    stats = {sha: [] for sha in sums}
    for seed in seeds:
        samples = series.read(folder / f"{seed}.csv", PAIRS)
        assert len(samples) == len(sums) * 48
        for i, sha in enumerate(series.order(sums, seed)):
            groups = [[], []]
            for j, row in enumerate(samples[48 * i : 48 * i + 48]):
                assert (row["sha"], int(row["pair"]), int(row["rev"])) == (
                    sha,
                    j,
                    j % 2,
                )
                assert (
                    int(row["checksum"]) == sums[sha]
                    and 0 < int(row["peak_kib"]) <= 32768
                )
                assert min(int(row[k]) for k in ("ref_ns", "work_ns")) > 0
                groups[j % 2].append(int(row["work_ns"]) / int(row["ref_ns"]))
            for g in groups:
                q = quantiles(g, method="inclusive")
                stats[sha].append(q[1])
                print("order", seed, sha[:10], *(round(x, 4) for x in q))
    for j in range(0, len(keys), 6):
        group = builds[j : j + 6]
        row = []
        for i in (0, 2, 4):
            scores = sum([stats[r["sha"]] for r in group[i : i + 2]], [])
            row.extend(round(x, 4) for x in (min(scores), median(scores), max(scores)))
        print(
            "summary",
            *keys[j][:3],
            *row,
            group[0]["symbol"],
            group[2]["symbol"],
            group[0]["proof_ns"],
            *(round(int(group[i]["code_ns"]) / 1e6, 3) for i in (0, 2)),
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    flags = opt.add_mutually_exclusive_group(required=True)
    flags.add_argument("--new", type=Path)
    flags.add_argument("--match", type=Path)
    args = opt.parse_args()
    if args.new:
        run(args.new)
    audit(args.new or args.match)
