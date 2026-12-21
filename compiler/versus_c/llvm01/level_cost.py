"""Cross the two optimization levels without changing Nova's normal defaults."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory

import stage_cost as sc
from versus_c.llvm01 import levels

MODES = levels.Profiles.MODES
CANDIDATES = MODES[2:]
PAIRS = tuple(("llvm", m) for m in MODES)
SEED = 201402


def extra(path):
    tmp = path.with_suffix(".bin")
    # Explicit separate output so objcopy never rewrites the test object.
    sp.run(
        ["objcopy", "--dump-section", f".text={tmp}", path, path.with_suffix(".copy")],
        check=True,
    )
    return dict(code=sc.digest(tmp.read_bytes()))


def schedule(sources):
    return sc.schedule(sources, PAIRS, seed=SEED)


def validate(root, version, sources, p):
    groups = sc.replay(root, version, sources, schedule(sources), MODES, p.lower)
    builds = sc.read(root / "builds.csv")
    baseline = {
        (r["module"], r["mode"]): r
        for r in sc.read(sc.HERE / f"stages{version}/builds.csv")
    }
    b = {(r["module"], r["mode"]): r for r in builds}
    for (name, m), r in b.items():
        ref = baseline[name, "llvm" if m == "llvm" else "word"]
        assert r["ir"] == ref["ir"] and len(r["code"]) == 64
        if m not in CANDIDATES:
            assert r["obj"] == ref["obj"]
    return groups, b


def choose(archives, candidates=CANDIDATES):
    rank = []
    for mode in candidates:
        passed = identical = 0
        ratios = []
        for version, (groups, b) in archives.items():
            for (name, _, m), rows in sorted(groups.items()):
                if m != mode:
                    continue
                r = median(y["total"] / x["total"] for x, y, _ in rows)
                ratios.append(r)
                passed += int(r <= 1.10)
                same = b[name, m]["code"] == b[name, "word"]["code"]
                identical += int(same and name != "refusal")
                print(
                    version,
                    name,
                    m,
                    round(100 * (r - 1), 3),
                    "same" if same else "different",
                )
        rank.append((-passed, -identical, max(ratios), mode))
    print("ranking: passed, identical except refusal, worst %, mode")
    for a, b, r, m in sorted(rank):
        print(-a, -b, round(100 * (r - 1), 3), m)
    return min(rank)[3]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=int, choices=(17, 19))
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--data", type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--fault", action="store_true")
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    g.add_argument("--check", action="store_true")
    a = parser.parse_args()
    if not __debug__ or (a.new and (a.data or a.new.exists())):
        parser.error("keep assertions, use a fresh directory")
    if not a.version and any(vars(a).values()):
        parser.error("supply one version for an individual run")
    sources = sc.stage_cases.sources()
    with levels.profiles() as p:
        if not a.version:
            archives = {
                v: validate(sc.HERE / f"levels{v}", v, sources, p) for v in (19, 17)
            }
            print("selected", choose(archives))
            return
        version = a.version
        root = a.new or a.data or sc.HERE / f"levels{version}"
        if a.match or a.new or a.check or a.fault:
            lib = sc.select(version, a.lib)
            with TemporaryDirectory() as work:
                tmp = Path(work)
                if a.fault:
                    import cursor_fault

                    return cursor_fault.verify(tmp, [str(lib.resolve())], p)
                builds = sc.prepare(tmp, version, sources, MODES, p.lower, extra=extra)
                for r in builds:
                    if r["module"] == "compact":
                        print(r["mode"], r["text"], r["code"][:12])
                if a.check:
                    return
                if a.match:
                    assert sc.read(root / "builds.csv") == [
                        {k: str(v) for k, v in r.items()} for r in builds
                    ]
                    assert json.loads((root / "env.json").read_text())[
                        "library"
                    ] == sc.digest(lib.read_bytes())
                    print("matched", len(builds))
                if a.new:
                    sc.run(
                        tmp,
                        root,
                        version,
                        lib,
                        builds,
                        sources,
                        schedule(sources),
                        p.lower,
                    )
        groups, _ = validate(root, version, sources, p)
        sc.report(groups)


if __name__ == "__main__":
    main()
