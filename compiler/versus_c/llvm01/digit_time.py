"""Measure three exact split-sum loops and the cost of a long reverse traversal."""

from functools import partial
import os
from statistics import median
from struct import iter_unpack, pack
import subprocess as sp
import sys

import direct
import direct_build as db
from direct_report import pct, summarize
from digit_check import driver
from digit_cases import DIRECT, NORMAL, evaluate
from select_check import baseline
import wide_sum as wide

ROUNDS = 32
COMMON = ("cpp", "rust", "goose")
BASE = ("c", "pair", "nova", "ir")
MODES = (*COMMON, *(p + m for p in ("", "cl_") for m in (*BASE, *wide.VARIANTS)))
LOCAL = (
    ("nova", "ir"),
    ("ir", "ir"),
    ("c", "ir"),
    ("c", "pair"),
    *((a, v) for v in wide.VARIANTS for a in ("ir", "pair", "c", v)),
    ("safe", "forward"),
    ("safe", "reverse"),
    ("forward", "reverse"),
)
PAIRS = tuple((p + a, p + b) for p in ("", "cl_") for a, b in LOCAL) + tuple(
    (a, p + "reverse") for p in ("", "cl_") for a in COMMON
)
schedule = partial(direct.schedule, rounds=ROUNDS, pairs=PAIRS, links=("ld",))


def setup(path, mode, variants=wide.VARIANTS):
    kind = mode.removeprefix("cl_")
    return db.prepare(path, "nova" if kind in (*variants, "ir") else kind)


def emit(
    path,
    mode,
    flags,
    variants=wide.VARIANTS,
    compiler=wide.emit,
    text=DIRECT,
    radices=NORMAL,
):
    kind = mode.removeprefix("cl_")
    if mode == kind and kind in (*COMMON, "c", "pair", "nova"):
        return db.module(path, kind, flags)
    if kind == "ir":
        (path / "work.c").write_text(baseline(text))
    if kind in variants:
        code, trace = compiler(text, kind)
        assert trace["work"]["digits"]["radices"] == list(radices)
        (path / "work.c").write_text(code)
    if mode == "cl_nova":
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
    db.command(
        path,
        cc,
        *flags,
        "-std=c11",
        "-I",
        db.HERE,
        *(["-DPAIR"] if kind == "pair" else []),
        "-c",
        "work.c",
        "-o",
        "work.o",
    )


def abi(mode):
    base = mode.removeprefix("cl_")
    return base if base in (*COMMON, "c") else "nova"


def build(root, sanitize, modes=MODES, compiler=emit, prepare=setup):
    result = db.build(
        root, sanitize, variants=modes, setup=prepare, emit=compiler, abi=abi
    )
    if not sanitize:
        old = db.runtime.read(db.HERE / "direct19/builds.csv")
        assert {r["binary"] for r in result[1] if r["mode"] in db.IMMUTABLE} == {
            r["binary"] for r in old if r["mode"] in modes
        }
        assert len({r["host"] for r in result[1] if abi(r["mode"]) == "nova"}) == 1
    return result


def extreme(root, paths, *, immutable):
    data = direct.data
    for n in (4096, data.LIMIT):
        for label, make in (
            ("first", lambda i: (int(i == 0), int(i == 0))),
            ("small", lambda i: (n - i, 1)),
            ("mixed", lambda i: (n - i, 7 if not i else 1 if i % 2 else -1)),
            ("empty", lambda i: (i, -i)),
        ):
            raw = b"".join(pack("<ii", *make(i)) for i in range(n))
            sums, state = data.model(raw)
            for fmt in data.FORMATS:
                key = f"{n}-{label}.{fmt}"
                path = root / key
                path.write_bytes(data.encode(raw, fmt))
                data.check(
                    paths, path, fmt, (sums, state), immutable=immutable, raw=raw
                )
                yield dict(
                    key=key,
                    n=n,
                    order=label,
                    fmt=fmt,
                    size=path.stat().st_size,
                    sha256=data.digest(path),
                    count=sums[0],
                    time_sum=sums[1],
                    value_sum=sums[2],
                )


def check_digits(
    root,
    paths,
    inputs,
    sanitize,
    *,
    header_file="direct.h",
    count=2,
    oracle=None,
    extra=(),
):
    # Link the same measured object to an independent host that exposes every field.
    cases = bytearray()
    outputs = bytearray()
    binary = [
        (root / key).read_bytes()
        for key, meta in inputs.items()
        if meta["fmt"] == "bin"
    ]
    for raw in [*binary, *extra]:
        rows = list(iter_unpack("<ii", raw))
        want = oracle(rows) if oracle else evaluate(rows, NORMAL)
        cases.extend(pack("<I", len(rows)) + raw)
        outputs.extend((" ".join(map(str, want)) + "\n").encode())
    header = f'#include "{header_file}"\n#include <stdio.h>\nextern S_Stats fn_work(Array_0_Item*);\n'
    (root / "observe.c").write_text(header + driver(count))
    flags = [*db.SAN, "-no-pie"] if sanitize else []
    selected = sorted({mode for mode, link in paths if abi(mode) == "nova"})
    for mode in selected:
        db.command(
            root,
            "gcc",
            "-O2",
            *flags,
            "-std=c11",
            "-I",
            db.HERE,
            "observe.c",
            root / mode / "work.o",
            "-o",
            "observe",
        )
        result = sp.run(
            [root / "observe"], input=cases, capture_output=True, timeout=30
        )
        assert (result.returncode, result.stdout, result.stderr) == (0, outputs, b""), (
            mode,
            result.stderr[:200],
        )
    print("raw digit observations", len(selected), flush=True)


def report(
    folder,
    orderings,
    seed,
    rounds,
    *,
    stress,
    modes=MODES,
    variants=wide.VARIANTS,
    base="ir",
    target=0.90,
    additional=None,
):
    groups, builds, peaks = summarize(folder, orderings, seed, rounds, modes)
    for variant in variants:
        passed = True
        for p in ("", "cl_"):
            mode = p + variant

            def values(ref):
                return groups["ld", 262144, "bin", (p + ref, mode), "full"]

            data = values(base)
            splits = [median(col) for col in zip(*data)][:5]
            worst = max(row[0] for row in data)
            c = median(row[0] for row in values("c"))
            limit = max(row[0] for row in values("c"))
            rss = peaks[mode, "ld"]
            size = int(builds[mode, "ld"]["size"]) / int(builds[p + base, "ld"]["size"])
            ok = (
                worst <= 1.10
                if stress
                else splits[0] <= target
                and max(splits[1:]) < 1
                and worst <= 1.05
                and c <= 1.1
                and limit <= 1.25
            )
            ok &= 0 < rss <= 32768 and size <= 1.15
            if additional:
                ok &= additional(groups, p, mode, stress)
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
                "size",
                pct(size),
                "rss",
                rss,
            )
        print(variant, "both passed", passed)


def main():
    stress = "--stress" in sys.argv
    if stress:
        sys.argv.remove("--stress")
    seeds = (2015273, 2015274) if stress else (2015271, 2015272)
    archive = "digit_stress19" if stress else "digit19"
    run = partial(
        direct.run,
        builder=build,
        modes=MODES,
        immutable=MODES,
        rounds=ROUNDS,
        orderings=schedule,
        archive=archive,
        sample_source=extreme if stress else None,
        check_inputs=check_digits,
    )
    direct.main(run, partial(report, stress=stress), seeds, schedule, ROUNDS, archive)


if __name__ == "__main__":
    main()
