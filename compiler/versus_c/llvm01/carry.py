"""Exact signed sums on the bounded, immutable journal interface of D120."""

from functools import partial
import os
from random import Random
import shutil
from statistics import median
from struct import pack
import sys

import direct
import direct_build as db
from direct_report import pct, summarize

ROUNDS = 32
SEEDS = (2015241, 2015242)
ARCHIVE = "carry19"
CHANGES = ("block", "third")
CARRIES = {**{k: k for k in CHANGES}, **{"c_" + k: k for k in CHANGES}}
MODES = (
    "cpp",
    "rust",
    "goose",
    *(p + m for p in ("", "cl_") for m in ("c", "nova", *CARRIES)),
)
PAIRS = (
    *(
        (p + a, p + b)
        for p in ("", "cl_")
        for a, b in (
            ("c", "nova"),
            ("nova", "nova"),
            *((ref, v) for v in CHANGES for ref in ("nova", "c", "c_" + v, v)),
        )
    ),
    *((ref, v) for ref in ("cpp", "rust", "goose") for v in CHANGES),
)
schedule = partial(direct.schedule, rounds=ROUNDS, pairs=PAIRS, links=("ld",))


def setup(path, mode):
    kind = mode.removeprefix("cl_")
    if kind not in CARRIES:
        return db.prepare(path, kind)
    name = "carry_" + kind + ".nova" if kind in CHANGES else "carry.c"
    src = db.HERE / name
    shutil.copyfile(src, path / ("work" + src.suffix))
    return db.digest(src)


def emit(path, mode, flags):
    kind = mode.removeprefix("cl_")
    if kind == mode and kind not in CARRIES:
        return db.module(path, kind, flags)
    if kind in ("nova", *CHANGES):
        db.command(
            path,
            sys.executable,
            "-S",
            db.HERE.parents[1] / "nova01.py",
            "--library",
            "--emit-c",
            "work.nova",
            "-o",
            "work.c",
        )
    cc = "clang" if kind != mode else "gcc"
    if cc == "clang" and db.SAN[0] in flags and os.getenv("CLANG_SAN_RESOURCE"):
        flags = [*flags, "-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    options = ["-DTHIRD"] if kind == "c_third" else []
    db.command(
        path,
        cc,
        *flags,
        "-std=c11",
        "-I",
        db.HERE,
        *options,
        "-c",
        "work.c",
        "-o",
        "work.o",
    )


def abi(mode):
    base = mode.removeprefix("cl_")
    return "nova" if base in CARRIES else base


def boundary(root, paths):
    data = direct.data
    probe = root / "carry_check"
    high, low = (1 << 31) - 1, -(1 << 31)
    edge = [
        low,
        high,
        1048575,
        -1048575,
        1048576,
        -1048576,
        1023,
        -1023,
        1024,
        -1024,
        0,
        1,
        -1,
    ]
    rng = Random(2015240)

    def verify(rows, expected=None):
        raw = b"".join(pack("<ii", x, y) for x, y in rows)
        result = data.model(raw)
        if expected is not None:
            assert result[0][0] == expected
        for fmt in data.FORMATS:
            probe.write_bytes(data.encode(raw, fmt))
            data.check(paths, probe, fmt, result, immutable=MODES, raw=raw)

    for k in (0, 1, 1023, 1024, 1025, 2047, 2048, 2049):
        verify([(k // 2 - i, edge[i % len(edge)]) for i in range(k + 1)], k)
    for v in (1048575, -1048575):
        verify([(high - i, v) for i in range(4098)], 4097)
    for n in (257, 4097, 16491):
        verify([(rng.choice(edge), rng.randint(low, high)) for _ in range(n)])
    print("13 extra files in both formats", flush=True)


def build(root, sanitize):
    paths, builds, costs = db.build(
        root, sanitize, variants=MODES, setup=setup, emit=emit, abi=abi
    )
    if not sanitize:
        old = db.runtime.read(db.HERE / "direct19/builds.csv")
        assert {r["binary"] for r in builds if r["mode"] in db.IMMUTABLE} == {
            r["binary"] for r in old if r["mode"] in MODES
        }
        assert len({r["host"] for r in builds if abi(r["mode"]) == "nova"}) == 1
    boundary(root, paths)
    return paths, builds, costs


def report(folder, orderings, seed, rounds):
    groups, builds, peaks = summarize(folder, orderings, seed, rounds, MODES)
    for variant in CHANGES:
        passed = True
        for p in ("", "cl_"):
            mode = p + variant

            def values(ref):
                return groups["ld", 262144, "bin", (p + ref, mode), "full"]

            base = values("nova")
            splits = [median(col) for col in zip(*base)][:5]
            worst = max(row[0] for row in base)
            c = median(row[0] for row in values("c"))
            limit = max(row[0] for row in values("c"))
            same = median(row[0] for row in values("c_" + variant))
            rss = peaks[mode, "ld"]
            size = int(builds[mode, "ld"]["size"]) / int(
                builds[p + "nova", "ld"]["size"]
            )
            ok = (
                splits[0] <= 0.95
                and max(splits[1:]) < 1
                and worst <= 1.05
                and c <= 1.1
                and limit <= 1.25
                and 0 < rss <= 32768
                and size <= 1.10
            )
            passed &= ok
            print(
                mode,
                "gate",
                ok,
                "splits",
                list(map(pct, splits)),
                "worst",
                pct(worst),
                "C",
                pct(c),
                pct(limit),
                "same",
                pct(same),
                "size",
                pct(size),
                "rss",
                rss,
            )
        print(variant, "both passed", passed)


if __name__ == "__main__":
    run = partial(
        direct.run,
        builder=build,
        modes=MODES,
        immutable=MODES,
        rounds=ROUNDS,
        orderings=schedule,
        archive=ARCHIVE,
    )
    direct.main(run, report, SEEDS, schedule, ROUNDS, ARCHIVE)
