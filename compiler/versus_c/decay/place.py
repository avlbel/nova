"""Two fixed code addresses, two controls, both role assignments. Linux x86-64."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from itertools import product
from math import sqrt
import os
from pathlib import Path
from statistics import median
import tempfile

import choice
import choose_check
import measure as m
from validate import NATIVE, write_object

SEEDS = (231211, 231223)
SLOTS = ("AA", "AB", "BA", "BB")
BUILD = "name shift roles source sha left lcode right rcode".split()
RAW = "name shift roles pair reverse left_ns right_ns checksum peak_kib".split()
CASES = {
    "full-clang": ("full", "clang", "c11", "bound"),
    "full-gcc": ("full", "gcc", "c11", "manual"),
    "full-llvm": ("full", "gcc", "llvm", "bound"),
    "dependent-gcc": ("dependent", "gcc", "c11", "bound"),
    "dependent-llvm": ("dependent", "clang", "llvm", "manual"),
}


def digest(raw):
    return sha256(raw).hexdigest()


def sources():
    return {
        t: (s, ref, y)
        for t, s, ref, y in choose_check.inputs()
        if t in ("full", "dependent")
    }


def compile_side(root, cc, kind, code, obj):
    if kind == "llvm":
        write_object(code, obj)
    else:
        src = root / "kernel.c"
        src.write_text(code)
        m.execute(cc, *m.FLAGS, "-DTASK=1", "-Dref=fn_apply", "-c", src, "-o", obj)


def addresses(root, exe):
    fields = next(
        line.split()
        for line in m.execute("objdump", "-h", exe).decode().splitlines()
        if line.split()[1:2] == [".text"]
    )
    start = int(fields[3], 16)
    m.execute("objcopy", "-O", "binary", "-j", ".text", exe, root / "code")
    code = (root / "code").read_bytes()
    for symbol in ("ref", "fn_apply"):
        address, size = m.symbol(exe, symbol)
        offset = address - start
        assert offset >= 0 and 0 < size <= 448 and offset + size <= len(code)
        yield address
        yield digest(code[offset : offset + size])


def prepare(root, w):
    docs = sources()
    apps = {}
    for name, (task, cc, kind, first) in CASES.items():
        src, ref, expected = docs[task]
        a, b = choice.checks(src, 1)[kind]
        manual = first == "manual"
        compile_side(
            root, cc, "c11" if manual else kind, ref if manual else a, root / "A.o"
        )
        compile_side(root, cc, kind, b, root / "B.o")
        for key in ("A", "B"):
            m.execute(
                "objcopy",
                "--redefine-sym",
                "fn_apply=ref",
                root / (key + ".o"),
                root / (key + "-left.o"),
            )
        for shift in (0, 64):
            pad = root / "pad.S"
            pad.write_text(
                f'.text\n.p2align 9\n.fill {512 + shift},1,0x90\n.section .note.GNU-stack,"",@progbits\n'
            )
            m.execute(cc, "-c", pad, "-o", root / "pad.o")
            for roles in SLOTS:
                exe = root / f"{name}-{shift}-{roles}"
                m.execute(
                    cc,
                    *m.FLAGS,
                    "-no-pie",
                    NATIVE / "paired.c",
                    root / "pad.o",
                    root / (roles[0] + "-left.o"),
                    root / "pad.o",
                    root / (roles[1] + ".o"),
                    "-o",
                    exe,
                )
                key = name, shift, roles
                assert m.execute(exe) == expected
                sha = digest(exe.read_bytes())
                w.writerow([*key, digest(src.encode()), sha, *addresses(root, exe)])
                apps[key] = exe, sha
        print("prepared", name, flush=True)
    return apps


def matrix(folder):
    builds = m.series.read(folder / "build.csv", BUILD)
    docs = sources()
    keys = list(product(CASES, (0, 64), SLOTS))
    entries = {}
    for key, r in zip(keys, builds, strict=True):
        name, shift, roles = key
        assert key == (r["name"], int(r["shift"]), r["roles"])
        assert r["source"] == digest(docs[CASES[name][0]][0].encode())
        assert len(r["sha"]) == 64
        for side, letter in zip(("left", "right"), roles):
            pos = int(r[side])
            assert pos % 512 == shift
            base = name, side
            assert entries.setdefault(base, pos - shift) == pos - shift
            code = r[side[0] + "code"]
            assert len(code) == 64
            assert entries.setdefault((name, letter), code) == code
        assert int(r["right"]) - int(r["left"]) == 1024
    for name in CASES:
        assert (entries[name, "A"] == entries[name, "B"]) == (name == "full-clang")
    return keys


def run(folder):
    assert os.sched_getaffinity(0) == {0} and "LLVM-19" in os.environ["NOVA_LLVM_LIB"]
    folder.mkdir()
    with tempfile.TemporaryDirectory() as work:
        with (folder / "build.csv").open("x") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(BUILD)
            apps = prepare(Path(work), w)
        assert matrix(folder) == list(apps)
        for seed in SEEDS:
            with (folder / f"{seed}.csv").open("x") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(RAW)
                for k in m.series.order(apps, seed):
                    exe, sha = apps[k]
                    assert digest(exe.read_bytes()) == sha
                    *pairs, last = (
                        m.execute("sh", "-c", '"$1" "$2"; exit $?', "_", exe, str(seed))
                        .decode()
                        .splitlines()
                    )
                    assert len(pairs) == 48
                    for j, line in enumerate(pairs):
                        w.writerow([*k, j, *line.split(), *last.split()])
                    f.flush()
                    print("sample", seed, *k, flush=True)


def audit(folder):
    keys = matrix(folder)
    docs = sources()
    scores = {}
    for seed in SEEDS:
        samples = m.series.read(folder / f"{seed}.csv", RAW)
        assert len(samples) == len(keys) * 48
        for i, k in enumerate(m.series.order(keys, seed)):
            name, shift, roles = k
            total = sum(docs[CASES[name][0]][2])
            for rev in (0, 1):
                values = []
                for j in range(rev, 48, 2):
                    row = samples[48 * i + j]
                    assert (row["name"], int(row["shift"]), row["roles"]) == k
                    assert int(row["pair"]) == j and int(row["reverse"]) == rev
                    assert (
                        int(row["checksum"]) == total
                        and 0 < int(row["peak_kib"]) <= 32768
                    )
                    left, right = int(row["left_ns"]), int(row["right_ns"])
                    assert min(left, right) > 0
                    values.append(left / right if roles == "BA" else right / left)
                scores[name, seed, rev, shift, roles] = median(values)
    for name in CASES:
        controls, raw, swaps = [], [], []
        for seed, rev, shift in product(SEEDS, (0, 1), (0, 64)):
            aa, ab, ba, bb = [scores[name, seed, rev, shift, r] for r in SLOTS]
            controls.extend((aa, bb))
            raw.extend((ab, ba))
            swaps.append(sqrt(ab * ba))
            print(
                name,
                seed,
                rev,
                shift,
                *(round(x, 5) for x in (aa, bb, ab, ba, swaps[-1])),
            )
        print(
            "summary",
            name,
            *(
                round(x, 5)
                for group in (controls, raw, swaps)
                for x in (min(group), median(group), max(group))
            ),
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    action = opt.add_mutually_exclusive_group(required=True)
    action.add_argument("--new", type=Path)
    action.add_argument("--match", type=Path)
    args = opt.parse_args()
    if args.new:
        run(args.new)
    audit(args.new or args.match)
