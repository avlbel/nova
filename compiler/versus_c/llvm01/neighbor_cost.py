"""Price warm builds separately from selection runtimes."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from short_cost import checked, levels, sc
from versus_c.llvm01 import neighbor


MODES = neighbor.Profile.MODES
SOURCES = {
    k: v
    for k, v in sc.stage_cases.sources().items()
    if k in ("flags", "interval", "adjacent", "refusal")
}


def schedule():
    return sc.schedule(
        SOURCES, tuple(("llvm", m) for m in MODES), rounds=128, seed=201421
    )


def validate(root, version):
    p = neighbor.Profile()
    groups = sc.replay(root, version, SOURCES, schedule(), MODES, p.lower)
    baseline = {
        (r["module"], r["mode"]): r
        for r in sc.read(sc.HERE / f"short{version}/builds.csv")
    }
    for row in sc.read(root / "builds.csv"):
        key, mode = row["module"], row["mode"]
        if mode in ("llvm", "route") or key != "adjacent":
            ref = baseline[key, "llvm" if mode == "llvm" else "route"]
            assert all(
                row[field] == ref[field]
                for field in ("ir", "obj", "optimized", "pipeline")
            )
        assert row["pipeline"] == p.settings[mode][1].decode()
        assert len(row["optimized"]) == len(row["code"]) == 64
    sc.report(groups)
    for (name, a, b), rows in groups.items():
        ratio = median(y["total"] / x["total"] for x, y, _ in rows)
        if a == b and abs(ratio - 1) > 0.05:
            print("noise", name)
        if ratio > 1.10:
            print("over110", name, b)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--data", type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    g.add_argument("--check", action="store_true")
    a = parser.parse_args()
    if not __debug__ or (a.new and (a.data or a.new.exists())):
        parser.error("keep assertions, use fresh directories")
    version = a.version
    root = a.new or a.data or sc.HERE / f"neighbor_cost{version}"
    if a.new or a.match or a.check:
        lib = sc.select(version, a.lib)
        with TemporaryDirectory() as work:
            tmp = Path(work)
            builds = checked(
                tmp, SOURCES, version, None, neighbor.Profile, neighbor.Checked
            )
            for row in builds:
                if row["module"] == "adjacent":
                    print(row["mode"], row["text"], row["obj"][:12])
            if a.check:
                return
            if a.match:
                assert sc.read(root / "builds.csv") == [
                    {k: str(v) for k, v in row.items()} for row in builds
                ]
                assert json.loads((root / "env.json").read_text())[
                    "library"
                ] == sc.digest(lib.read_bytes())
                print("matched", len(builds))
            if a.new:
                with levels.profiles(neighbor.Profile) as p:
                    sc.run(
                        tmp, root, version, lib, builds, SOURCES, schedule(), p.lower
                    )
    validate(root, version)


if __name__ == "__main__":
    main()
