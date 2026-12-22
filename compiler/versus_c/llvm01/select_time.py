"""One private two-loop program, with/without forwarding. Reuse D120 executables."""

from functools import partial
import os
from statistics import median

import direct
import direct_build as db
from direct_report import pct, summarize
from select_check import WIDE, baseline, generate

MODES = ("c", "nova", "stage", "joined")
PAIRS = (
    ("stage", "joined"),
    ("nova", "joined"),
    ("c", "joined"),
    ("c", "stage"),
    ("stage", "stage"),
    ("joined", "joined"),
    ("nova", "nova"),
)
ARCHIVE = "select19"
SEEDS = (2015211, 2015212)
ROUNDS = 40
schedule = partial(direct.schedule, rounds=ROUNDS, pairs=PAIRS)


def setup(path, mode):
    if mode in ("c", "nova"):
        return db.prepare(path, mode)
    (path / "work.nova").write_text(WIDE)
    return db.digest(path / "work.nova")


def emit(path, mode, flags):
    if mode in ("c", "nova"):
        return db.module(path, mode, flags)
    if mode == "stage":
        code = baseline(WIDE)
    else:
        code, trace = generate(WIDE)
        assert trace["work"]["fused"]
    (path / "work.c").write_text(code)
    cc = "gcc"
    if "-no-pie" not in flags and db.SAN[0] in flags and os.getenv("SELECT_CLANG"):
        cc = "clang"
        if os.getenv("CLANG_SAN_RESOURCE"):
            flags = [*flags, "-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    db.command(path, cc, *flags, "-std=c11", "-c", "work.c", "-o", "work.o")


def build(root, sanitize):
    paths, builds, costs = db.build(
        root,
        sanitize,
        variants=MODES,
        setup=setup,
        emit=emit,
        abi=lambda m: "c" if m == "c" else "nova",
    )
    if not sanitize:
        old = db.runtime.read(db.HERE / "direct19/builds.csv")
        assert {r["binary"] for r in builds if r["mode"] in ("c", "nova")} == {
            r["binary"] for r in old if r["mode"] in ("c", "nova")
        }
        assert len({r["host"] for r in builds if r["mode"] != "c"}) == 1
    return paths, builds, costs


def report(folder, schedule, seed, rounds):
    groups, builds, peaks = summarize(folder, schedule, seed, rounds, MODES)
    passed = True
    for link in db.LINKS:

        def against(ref):
            return groups[link, 262144, "bin", (ref, "joined"), "full"]

        cells = against("stage")
        splits = [median(col) for col in zip(*cells)][:5]
        worst = max(r[0] for r in cells)
        handwritten = median(r[0] for r in against("nova"))
        size = int(builds["joined", link]["size"]) / int(builds["stage", link]["size"])
        rss = peaks["joined", link]
        ok = (
            splits[0] <= 0.95
            and max(splits[1:]) < 1
            and worst <= 1.05
            and handwritten <= 1.1
            and rss <= min(32768, peaks["stage", link] + 1024)
            and size <= 1.20
        )
        print(
            link,
            "gate",
            ok,
            "splits",
            list(map(pct, splits)),
            "worst",
            pct(worst),
            "direct",
            pct(handwritten),
            "size",
            pct(size),
            "rss",
            rss,
        )
        passed &= ok
    print("both linkers passed", passed)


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
