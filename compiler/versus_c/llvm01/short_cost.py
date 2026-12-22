"""Validate and independently price reduced pass pipelines."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import level_cost as lc
from level_cost import levels, sc
from versus_c.llvm01 import short_passes as short

MODES = short.Short.MODES
PAIRS = tuple(("llvm", m) for m in MODES)
SEED = 201410


def schedule(sources):
    return sc.schedule(sources, PAIRS, seed=SEED)


def validate(root, version, sources, p):
    groups = sc.replay(root, version, sources, schedule(sources), MODES, p.lower)
    baseline = {
        (r["module"], r["mode"]): r
        for r in sc.read(sc.HERE / f"levels{version}/builds.csv")
    }
    b = {(r["module"], r["mode"]): r for r in sc.read(root / "builds.csv")}
    for (name, m), r in b.items():
        ref = baseline[name, "llvm" if m == "llvm" else "word"]
        assert r["ir"] == ref["ir"] and len(r["code"]) == len(r["optimized"]) == 64
        if m in short.BASES:
            assert r["obj"] == baseline[name, m]["obj"]
        assert r["pipeline"] == short.Short.settings[m][1].decode()
    return groups, b


def checked(tmp, sources, version, dump, profile=short.Short, verifier=short.Checked):
    with levels.profiles(verifier) as p:

        def extra(path):
            if dump:
                (dump / (path.stem + ".ll")).write_bytes(p.ir)
            return dict(
                **lc.extra(path),
                optimized=p.optimized,
                pipeline=p.settings[p.mode][1].decode(),
            )

        builds = sc.prepare(tmp, version, sources, profile.MODES, p.lower, extra=extra)
    with levels.profiles(profile) as p:
        for r in builds:
            mode = r["mode"]
            name = r["module"]
            ir = p.lower(sources[name], mode)
            obj = tmp / "ordinary.o"
            sc.build.write_object(ir, obj)
            assert sc.digest(obj.read_bytes()) == r["obj"]
            if name == "compact":
                print(mode, r["text"], r["code"][:12])
    return builds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=int, choices=(17, 19))
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--dump", type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--fault", action="store_true")
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    g.add_argument("--check", action="store_true")
    a = parser.parse_args()
    if (
        not __debug__
        or (a.new and (a.data or a.new.exists()))
        or (a.dump and (not a.check or a.dump.exists()))
    ):
        parser.error("keep assertions, use fresh directories, dump only with --check")
    if not a.version and any(vars(a).values()):
        parser.error("supply one version for a single run")
    sources = sc.stage_cases.sources()
    if not a.version:
        with levels.profiles(short.Short) as p:
            archives = {
                v: validate(sc.HERE / f"short{v}", v, sources, p) for v in (19, 17)
            }
            print("selected", lc.choose(archives, short.CANDIDATES))
        return
    version = a.version
    root = a.new or a.data or sc.HERE / f"short{version}"
    if a.check or a.fault or a.match or a.new:
        lib = sc.select(version, a.lib)
        with TemporaryDirectory() as work:
            tmp = Path(work)
            if a.fault:
                import cursor_fault

                with levels.profiles(short.Checked) as p:
                    return cursor_fault.verify(tmp, [str(lib.resolve())], p)
            if a.dump:
                a.dump.mkdir()
            builds = checked(tmp, sources, version, a.dump)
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
                with levels.profiles(short.Short) as p:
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
    with levels.profiles(short.Short) as p:
        groups, _ = validate(root, version, sources, p)
    sc.report(groups)
    for (name, a, b), rows in groups.items():
        if (
            a == b
            and abs(median(y["total"] / x["total"] for x, y, _ in rows) - 1) > 0.05
        ):
            print("noise", name)


if __name__ == "__main__":
    main()
