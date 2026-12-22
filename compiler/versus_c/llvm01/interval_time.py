"""Cross one-pass suffix thresholds with full rescans on exactly the D127 tasks."""

from functools import partial
from statistics import median
import sys

import digit_time as before
from digit_time import direct, db, wide, COMMON, ROUNDS, pct
import interval_sum as current

VARIANTS = current.VARIANTS
GENERATED = ("reverse", "forward", *VARIANTS)
MODES = (*COMMON, *(p + m for p in ("", "cl_") for m in ("c", "ir", *GENERATED)))
LOCAL = (
    *((a, v) for v in VARIANTS for a in ("ir", "reverse", "forward", "c", v)),
    ("interval", "window"),
    ("ir", "ir"),
    ("ir", "reverse"),
    ("reverse", "reverse"),
)
PAIRS = tuple((p + a, p + b) for p in ("", "cl_") for a, b in LOCAL) + tuple(
    (a, p + v) for p in ("", "cl_") for a in COMMON for v in VARIANTS
)
schedule = partial(direct.schedule, rounds=ROUNDS, pairs=PAIRS, links=("ld",))


def compile_variant(text, kind):
    return current.emit(text, kind) if kind in VARIANTS else wide.emit(text, kind)


def build(root, sanitize):
    result = before.build(
        root,
        sanitize,
        modes=MODES,
        compiler=partial(before.emit, variants=GENERATED, compiler=compile_variant),
        prepare=partial(before.setup, variants=GENERATED),
    )
    if not sanitize:
        old = db.runtime.read(db.HERE / "digit19/builds.csv")
        keys = {(r["mode"], r["link"]): r["binary"] for r in old}
        for row in result[1]:
            if row["mode"].removeprefix("cl_") not in VARIANTS:
                assert row["binary"] == keys[row["mode"], row["link"]]
    return result


def extra(groups, p, mode, stress):
    if stress:
        ratio = max(
            r[0] for r in groups["ld", 262144, "bin", (p + "ir", mode), "kernel"]
        )
        print(mode, "max kernel", pct(ratio))
        return ratio <= 1.25
    ratio = median(
        r[0] for r in groups["ld", 262144, "bin", (p + "reverse", mode), "full"]
    )
    print(mode, "vs reverse", pct(ratio))
    return ratio <= 1.05


def main():
    stress = "--stress" in sys.argv
    if stress:
        sys.argv.remove("--stress")
    seeds = (2015283, 2015284) if stress else (2015281, 2015282)
    archive = "interval_stress19" if stress else "interval19"
    run = partial(
        direct.run,
        builder=build,
        modes=MODES,
        immutable=MODES,
        rounds=ROUNDS,
        orderings=schedule,
        archive=archive,
        sample_source=before.extreme if stress else None,
        check_inputs=before.check_digits,
    )
    report = partial(
        before.report, stress=stress, modes=MODES, variants=VARIANTS, additional=extra
    )
    direct.main(run, report, seeds, schedule, ROUNDS, archive)


if __name__ == "__main__":
    main()
