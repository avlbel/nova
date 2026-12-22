"""Warm cost of selection including the version read, even for refusals."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from short_cost import levels, sc
from versus_c.llvm01 import isolate

MODES = ("llvm", *isolate.CANDIDATES)
SOURCES = sc.stage_cases.sources()
SOURCES["joined"] = (
    SOURCES["compact"] + "fn pick" + SOURCES["adjacent"].split("fn work", 1)[1]
)


def schedule(version, sources, repeat):
    pairs = [("llvm", m) for m in MODES]
    seed = {17: 201463, 19: 201464}[version] + 2 * bool(repeat)
    return sc.schedule(sources, pairs, 256 if repeat else 128, seed)


def chosen(version, name, mode):
    if version != 19 or mode == "llvm":
        return ()
    if name == "adjacent":
        return ("work",)
    if name == "joined" and mode == "local":
        return ("pick",)
    return ()


def prepare(tmp, version, sources, p):
    def more(path):
        name, mode = path.stem.split("-")
        assert p.selected == chosen(version, name, mode)
        extra = 0
        if name == "joined":
            extra = sc.stage_cases.check(tmp, "adjacent", path, symbol="fn_pick")
        return dict(selected=" ".join(p.selected), extra=extra, pipeline=p.mode)

    builds = sc.prepare(tmp, version, sources, MODES, p.lower, extra=more)
    verify(version, builds)
    return builds


def verify(version, builds):
    base = {r["module"]: r for r in builds if r["mode"] == "llvm"}
    for r in builds:
        name, mode = r["module"], r["mode"]
        selected = chosen(version, name, mode)
        assert tuple(r["selected"].split()) == selected
        assert int(r["extra"]) == (6 if name == "joined" else 0)
        assert r["pipeline"] == ("route" if selected and mode == "solo" else "llvm")
        if not selected:
            assert r["ir"] == base[name]["ir"] and r["obj"] == base[name]["obj"]
        else:
            assert r["obj"] != base[name]["obj"]
            if mode == "solo":
                (ref,) = (
                    x
                    for x in sc.read(sc.HERE / "wide_cost19/builds.csv")
                    if x["module"] == name and x["mode"] == "loop64"
                )
                assert all(ref[k] == r[k] for k in ("ir", "obj", "source"))


def replay(root, version, sources, repeat):
    p = isolate.profile(version)()
    groups = sc.replay(
        root, version, sources, schedule(version, sources, repeat), MODES, p.lower
    )
    verify(version, sc.read(root / "builds.csv"))
    sc.report(groups)
    flagged = set()
    for mode in MODES:
        refused = []
        ratios = {}
        for (name, _, candidate), rows in groups.items():
            if candidate != mode:
                continue
            ratio = median(y["total"] / x["total"] for x, y, _ in rows)
            ratios[name] = ratio
            if not chosen(version, name, mode):
                refused.append(ratio)
            if (mode == "llvm" and abs(ratio - 1) > 0.05) or ratio > 1.10:
                flagged.add(name)
        if refused and mode != "llvm" and median(refused) > 1.05:
            flagged.update(k for k in sources if not chosen(version, k, mode))
        print(
            mode,
            "max",
            max(ratios.values()),
            "refusals",
            len(refused),
            median(refused) if refused else "-",
        )
    print("repeat", *sorted(flagged))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, choices=(17, 19), type=int)
    parser.add_argument("--repeat", nargs="+", choices=tuple(SOURCES))
    parser.add_argument("--data", type=Path)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--match", action="store_true")
    actions.add_argument("--check", action="store_true")
    actions.add_argument("--new", type=Path)
    args = parser.parse_args()
    version = args.version
    if not __debug__ or args.new and (args.data or args.new.exists()):
        parser.error("keep assertions, use a fresh directory")
    sources = {k: v for k, v in SOURCES.items() if not args.repeat or k in args.repeat}
    suffix = "_repeat" if args.repeat else ""
    root = args.new or args.data or sc.HERE / f"isolate_cost{version}{suffix}"
    if args.check or args.match or args.new:
        lib = sc.select(version)
        with TemporaryDirectory() as work, levels.profiles(isolate.profile()) as p:
            tmp = Path(work)
            builds = prepare(tmp, version, sources, p)
            if args.check:
                return
            if args.match:
                assert json.loads((root / "env.json").read_text())[
                    "library"
                ] == sc.digest(lib.read_bytes())
                assert sc.read(root / "builds.csv") == [
                    {k: str(v) for k, v in row.items()} for row in builds
                ]
                print("matched", len(builds))
            if args.new:
                sc.run(
                    tmp,
                    root,
                    version,
                    lib,
                    builds,
                    sources,
                    schedule(version, sources, args.repeat),
                    p.lower,
                )
    replay(root, version, sources, args.repeat)


if __name__ == "__main__":
    main()
