"""Price a proven increment and an explicit predicate on the D122 files."""

from functools import partial
from statistics import median
import subprocess as sp

import select_count as sc
from direct_report import pct, summarize

VARIANTS = ("guardless", "predicate")
MODES = (
    "c",
    "cl_c",
    "cpp",
    "rust",
    "goose",
    "joined",
    "cl_joined",
    *(p + m for p in ("", "cl_") for m in VARIANTS),
)
PAIRS = (
    *(
        (p + a, p + b)
        for p in ("", "cl_")
        for a, b in (
            ("joined", "guardless"),
            ("joined", "predicate"),
            ("guardless", "predicate"),
            ("c", "guardless"),
            ("c", "predicate"),
            ("joined", "joined"),
            ("guardless", "guardless"),
            ("predicate", "predicate"),
        )
    ),
    *((a, b) for a in ("cpp", "rust", "goose") for b in VARIANTS),
)
SEEDS = (2015231, 2015232)
ARCHIVE = "tally19"
schedule = partial(sc.direct.schedule, rounds=sc.ROUNDS, pairs=PAIRS, links=("ld",))


def options(mode):
    variant = mode.removeprefix("cl_")
    if variant in VARIANTS:
        return mode.replace(variant, "joined"), variant
    return mode, None


def setup(path, mode):
    return sc.setup(path, options(mode)[0])


def emit(path, mode, flags):
    m, v = options(mode)
    sc.emit(path, m, flags, v)


def audit(args, paths, builds, archive=ARCHIVE, prior="select_count19"):
    old = sc.db.runtime.read(sc.db.HERE / prior / "builds.csv") if prior else []
    earlier = {(r["mode"], r["link"]): r["binary"] for r in old}
    for r in builds:
        key = r["mode"], r["link"]
        if key in earlier:
            assert r["binary"] == earlier[key]
        if args.match or args.new:
            text = sp.check_output(
                ["objdump", "-d", "--disassemble=fn_work", paths[key]], text=True
            )
            ins = [
                line.split("\t")[2].split()[0]
                for line in text.splitlines()
                if line.count("\t") >= 2 and line.split("\t")[2].split()
            ]
            ops = sorted(
                set(
                    x
                    for x in ins
                    if x.startswith(("set", "padd", "psub", "pcmp", "cmov", "pshuf"))
                )
            )
            print(
                *key, "bytes", r["length"], "entry", r["entry"], "ops", ops, flush=True
            )
    if args.new and args.repeat:
        first = sc.db.runtime.read(sc.db.HERE / archive / "builds.csv")
        assert [{k: str(v) for k, v in row.items()} for row in builds] == first


def report(folder, orderings, seed, rounds):
    groups, builds, peaks = summarize(folder, orderings, seed, rounds, MODES)
    for variant in VARIANTS:
        passed = True
        for p in ("", "cl_"):

            def against(ref):
                return groups["ld", 262144, "bin", (p + ref, p + variant), "full"]

            cells = against("joined")
            splits = [median(col) for col in zip(*cells)][:5]
            worst = max(r[0] for r in cells)
            c = median(r[0] for r in against("c"))
            limit = max(r[0] for r in against("c"))
            size = int(builds[p + variant, "ld"]["size"]) / int(
                builds[p + "joined", "ld"]["size"]
            )
            rss = peaks[p + variant, "ld"]
            ok = (
                splits[0] <= 0.9
                and max(splits[1:]) < 1
                and worst <= 1.05
                and c <= 1.1
                and limit <= 1.25
                and 0 < rss <= 32768
                and size <= 1.10
            )
            print(
                p + variant,
                "gate",
                ok,
                "splits",
                list(map(pct, splits)),
                "worst",
                pct(worst),
                "C",
                pct(c),
                pct(limit),
                "size",
                pct(size),
                "rss",
                rss,
            )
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
