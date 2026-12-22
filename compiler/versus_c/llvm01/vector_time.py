"""Run the isolated vector reductions against the measured scalar ELF files."""

from functools import partial
import os
from statistics import median

import tally_time as old
import tally_vector as vec
from direct_report import pct, summarize

sc = old.sc
db = sc.db
SEEDS = (2015251, 2015252)
ARCHIVE = "vector_count19"
MODES = (
    "cpp",
    "goose",
    "rust",
    *(p + v for p in ("", "cl_") for v in ("c", "guardless", *vec.VARIANTS)),
)
PAIRS = tuple(
    (ref, p + v)
    for p in ("", "cl_")
    for v in vec.VARIANTS
    for ref in (p + "guardless", p + "c", "rust", "cpp", "goose", p + v)
) + tuple((p + "guardless", p + "guardless") for p in ("", "cl_"))
schedule = partial(sc.direct.schedule, rounds=sc.ROUNDS, pairs=PAIRS, links=("ld",))


def setup(path, mode):
    if mode.removeprefix("cl_") in vec.VARIANTS:
        return sc.setup(path, "joined")
    return old.setup(path, mode)


def emit(path, mode, flags):
    kind = mode.removeprefix("cl_")
    if kind not in vec.VARIANTS:
        return old.emit(path, mode, flags)
    code, trace = vec.emit(sc.BASE, kind)
    assert trace["work"]["selection"]["count_site"] == "20:17"
    (path / "work.c").write_text(code)
    cc = "clang" if kind != mode else "gcc"
    if cc == "clang" and db.SAN[0] in flags and os.getenv("CLANG_SAN_RESOURCE"):
        flags = [*flags, "-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    db.command(
        path,
        cc,
        *flags,
        *vec.flags(kind),
        "-std=c11",
        "-I",
        db.HERE,
        "-c",
        "work.c",
        "-o",
        "work.o",
    )


def audit(args, paths, builds):
    old.audit(args, paths, builds, ARCHIVE)
    earlier = {
        (r["mode"], r["link"]): r["binary"]
        for r in db.runtime.read(db.HERE / "tally19/builds.csv")
    }
    for r in builds:
        key = r["mode"], r["link"]
        if key in earlier:
            assert r["binary"] == earlier[key]


def report(folder, orderings, seed, rounds, modes=MODES, variants=vec.VARIANTS):
    groups, builds, peaks = summarize(folder, orderings, seed, rounds, modes)
    for variant in variants:
        passed = True
        for p in ("", "cl_"):
            mode = p + variant
            base = p + "guardless"

            def values(ref, metric):
                return groups["ld", 262144, "bin", (ref, mode), metric]

            ok = True
            for metric, threshold, rust_limit in (
                ("kernel", 0.80, 1.15),
                ("full", 0.97, 1.10),
            ):
                rows = values(base, metric)
                splits = [median(col) for col in zip(*rows)][:5]
                worst = max(r[0] for r in rows)
                rust = median(r[0] for r in values("rust", metric))
                ok &= (
                    splits[0] <= threshold
                    and max(splits[1:]) < 1
                    and worst <= 1.05
                    and rust <= rust_limit
                )
                print(
                    mode,
                    metric,
                    list(map(pct, splits)),
                    "worst",
                    pct(worst),
                    "rust",
                    pct(rust),
                )
            size = int(builds[mode, "ld"]["size"]) / int(builds[base, "ld"]["size"])
            rss = peaks[mode, "ld"]
            ok &= size <= 1.10 and 0 < rss <= 32768
            print(mode, "gate", ok, "size", pct(size), "rss", rss)
            passed &= ok
        print(variant, "both passed", passed)


if __name__ == "__main__":
    run = partial(
        sc.run,
        modes=MODES,
        prepare=setup,
        compiler=emit,
        orderings=schedule,
        audit=audit,
    )
    sc.direct.main(run, report, SEEDS, schedule, sc.ROUNDS, ARCHIVE)
