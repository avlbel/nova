"""Warm object builds for the alignment probe."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from neighbor_cost import SOURCES, checked, levels, sc
from versus_c.llvm01 import align_hint

PAIRS = (("llvm", "llvm"), ("llvm", "aligned"), ("quad", "aligned"))


def schedule():
    return sc.schedule(SOURCES, PAIRS, rounds=128, seed=201440)


def validate(root, version):
    p = align_hint.Profile()
    groups = sc.replay(root, version, SOURCES, schedule(), p.MODES, p.lower)
    baseline = {
        (r["module"], r["mode"]): r
        for r in sc.read(sc.HERE / f"unroll_cost{version}/builds.csv")
    }
    for row in sc.read(root / "builds.csv"):
        key, mode = row["module"], row["mode"]
        assert row["pipeline"] == p.settings[mode][1].decode()
        control = baseline[key, "quad" if mode == "aligned" else mode]
        if key == "adjacent" and mode == "aligned":
            assert row["ir"] != control["ir"] and row["text"] == control["text"]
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
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--new", type=Path)
    actions.add_argument("--match", action="store_true")
    actions.add_argument("--check", action="store_true")
    a = parser.parse_args()
    if not __debug__ or (a.new and (a.data or a.new.exists())):
        parser.error("keep assertions, use a fresh directory")
    root = a.new or a.data or sc.HERE / f"align_cost{a.version}"
    if a.new or a.match or a.check:
        lib = sc.select(a.version)
        with TemporaryDirectory() as work:
            tmp = Path(work)
            builds = checked(
                tmp, SOURCES, a.version, None, align_hint.Profile, align_hint.Checked
            )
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
                with levels.profiles(align_hint.Profile) as p:
                    sc.run(
                        tmp, root, a.version, lib, builds, SOURCES, schedule(), p.lower
                    )
    validate(root, a.version)


if __name__ == "__main__":
    main()
