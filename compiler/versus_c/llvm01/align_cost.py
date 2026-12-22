"""Warm object builds for the alignment probe."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from neighbor_cost import SOURCES, checked, levels, sc
from versus_c.llvm01 import align_hint, loop_hint


def schedule(candidate, wide=False):
    pairs = (("llvm", "llvm"), ("llvm", candidate), ("quad", candidate))
    seed = 201450 if candidate == "loop64" else 201440
    return sc.schedule(SOURCES, pairs, rounds=128, seed=201452 if wide else seed)


def validate(root, version, profile, candidate, wide=False):
    p = profile()
    groups = sc.replay(
        root, version, SOURCES, schedule(candidate, wide), p.MODES, p.lower
    )
    baseline = {
        (r["module"], r["mode"]): r
        for r in sc.read(sc.HERE / f"unroll_cost{version}/builds.csv")
    }
    for row in sc.read(root / "builds.csv"):
        key, mode = row["module"], row["mode"]
        assert row["pipeline"] == p.settings[mode][1].decode()
        control = baseline[key, "quad" if mode == candidate else mode]
        if key == "adjacent" and mode == candidate:
            assert row["ir"] != control["ir"]
            if mode == "loop64":
                (ref,) = [
                    r
                    for r in sc.read(sc.HERE / f"loop_probe{version}.csv")
                    if r["module"] == "solo" and r["mode"] == mode
                ]
                assert row["obj"] == ref["obj"] and row["text"] == ref["section"]
            else:
                assert row["text"] == control["text"]
        else:
            assert all(
                row[k] == control[k] for k in ("ir", "obj", "optimized", "pipeline")
            )
    sc.report(groups)
    for (name, a, b), rows in groups.items():
        ratio = median(y["total"] / x["total"] for x, y, _ in rows)
        if (a == b and abs(ratio - 1) > 0.05) or ratio > 1.10:
            print("outside threshold", name, a, b, ratio)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--data", type=Path)
    series = parser.add_mutually_exclusive_group()
    series.add_argument("--loop64", action="store_true")
    series.add_argument(
        "--wide", action="store_true", help="loop64 follow-up on LLVM 19"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--new", type=Path)
    actions.add_argument("--match", action="store_true")
    actions.add_argument("--check", action="store_true")
    a = parser.parse_args()
    if not __debug__ or (a.new and (a.data or a.new.exists())):
        parser.error("keep assertions, use a fresh directory")
    if a.wide and a.version != 19:
        parser.error("--wide requires LLVM 19")
    if a.loop64 or a.wide:
        profile, checker, candidate, prefix = (
            loop_hint.Cost,
            loop_hint.CostChecked,
            "loop64",
            "wide" if a.wide else "loop",
        )
    else:
        profile, checker, candidate, prefix = (
            align_hint.Profile,
            align_hint.Checked,
            "aligned",
            "align",
        )
    root = a.new or a.data or sc.HERE / f"{prefix}_cost{a.version}"
    if a.new or a.match or a.check:
        lib = sc.select(a.version)
        with TemporaryDirectory() as work:
            tmp = Path(work)
            builds = checked(tmp, SOURCES, a.version, None, profile, checker)
            if a.check:
                return
            if a.match:
                assert sc.read(root / "builds.csv") == [
                    {k: str(v) for k, v in row.items()} for row in builds
                ]
                assert json.loads((root / "env.json").read_text())[
                    "library"
                ] == sc.digest(lib.read_bytes())
            if a.new:
                with levels.profiles(profile) as p:
                    sc.run(
                        tmp,
                        root,
                        a.version,
                        lib,
                        builds,
                        SOURCES,
                        schedule(candidate, a.wide),
                        p.lower,
                    )
    validate(root, a.version, profile, candidate, a.wide)


if __name__ == "__main__":
    main()
