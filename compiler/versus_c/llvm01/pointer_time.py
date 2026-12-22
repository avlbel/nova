"""Cross a loop-invariant data pointer with an optional OpenMP SIMD reduction."""

from functools import partial
import os
from struct import iter_unpack
import sys

import vector_time as vt
from vector_time import sc, db, vec

SEEDS = (2015261, 2015262)
CROSS = {
    "joined": (
        "current.id != events[pos + 1].id",
        "current.stock > events[pos + 1].id",
    ),
    "c": ("[i-1].f_id !=", "[i-1].f_stock >"),
    "cpp": ("[i-1].f_id !=", "[i-1].f_stock >"),
    "rust": ("p[0].id !=", "p[0].stock >"),
    "goose": ("items[i-1].id !=", "items[i-1].stock >"),
}
VECTORS = (*vec.PLAIN, *vec.VARIANTS, "pointer")
MODES = (
    "cpp",
    "rust",
    "goose",
    *(p + v for p in ("", "cl_") for v in ("c", "guardless", *VECTORS)),
)
LOCAL = (
    *(
        (v, "pointer")
        for v in ("guardless", "c", "sse2", "omp", "local", "local_flag", "plain")
    ),
    ("plain", "local"),
    ("plain", "omp"),
    ("plain", "flag"),
    ("local", "local_flag"),
    ("flag", "omp"),
    ("flag", "local_flag"),
    ("guardless", "plain"),
    *((v, v) for v in ("guardless", "plain", "local", "omp", "pointer")),
)
PAIRS = tuple((p + a, p + b) for p in ("", "cl_") for a, b in LOCAL) + tuple(
    (ref, p + "pointer") for p in ("", "cl_") for ref in ("cpp", "rust", "goose")
)
schedule = partial(sc.direct.schedule, rounds=sc.ROUNDS, pairs=PAIRS, links=("ld",))


def sources(cross):
    out = {}
    for kind, (old, new) in CROSS.items():
        raw = sc.SOURCES[kind]
        assert raw.count(old) == 1
        out[kind] = raw.replace(old, new) if cross else raw
    return out


def model(raw):
    rows = list(iter_unpack("<ii", raw))
    return (sum(x[1] > y[0] for x, y in zip(rows, rows[1:])), 0, 0), raw


def setup(path, mode, src):
    kind = mode.removeprefix("cl_")
    return sc.setup(path, kind if kind in src else "joined", src)


def emit(path, mode, flags, src):
    kind = mode.removeprefix("cl_")
    if kind in src:
        return sc.emit(path, mode, flags)
    if kind == "guardless":
        code, trace = sc.generate(src["joined"], kind)
    else:
        code, trace = vec.emit(src["joined"], kind)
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


def audit(args, paths, builds, archive, cross):
    prior = None if cross else vt.ARCHIVE
    vt.old.audit(args, paths, builds, archive, prior)
    by = {(r["mode"], r["link"]): r for r in builds}
    for p in ("", "cl_"):
        for a, b in (("plain", "flag"), ("local", "local_flag")):
            x, y = (by[p + v, "ld"] for v in (a, b))
            print(
                p + a,
                p + b,
                "object equal",
                x["obj"] == y["obj"],
                "ELF equal",
                x["binary"] == y["binary"],
            )


def main():
    cross = "--cross" in sys.argv
    if cross:
        sys.argv.remove("--cross")
    src = sources(cross)
    archive = "pointer_cross19" if cross else "pointer19"
    run = partial(
        sc.run,
        modes=MODES,
        prepare=partial(setup, src=src),
        compiler=partial(emit, src=src),
        orderings=schedule,
        audit=partial(audit, archive=archive, cross=cross),
        reference=model if cross else sc.model,
        metadata=dict(cross=cross, variant_flags={v: vec.flags(v) for v in VECTORS}),
    )
    report = partial(vt.report, modes=MODES, variants=("pointer",))
    sc.direct.main(run, report, SEEDS, schedule, sc.ROUNDS, archive)


if __name__ == "__main__":
    main()
