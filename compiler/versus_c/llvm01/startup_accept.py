"""Acceptance on two pinned compiler revisions with exact tree verification."""

import argparse
import json
from pathlib import Path
import tempfile

import startup as s
from startup import lay, sc

NEW = "53d203ec254467f50427df8c37e7ea28faa34b7f"
PAIRS = (("stock", "stock"), ("stock", "split"))
TASKS = {
    19: (*s.TASKS, "c", "bad-c", "bad", "graph", "dense32"),
    17: ("object", "dense32", "bad"),
}
SEEDS = {19: 201406, 17: 201407}


def cases():
    cases = s.programs()
    cases["dense32"] = (
        sc.stage_cases.sources()["dense32"].encode(),
        cases["object"][1],
        0,
    )
    text = b"fn main() -> i32 {\n let x: i32 = true\n return missing\n}\n"
    unsupported = (s.EX / "strings.nova").read_bytes()
    for name, args in [
        ("double", ["--check"]),
        ("graph-double", ["--backend", "llvm", "--check"]),
    ]:
        cases[name] = (text, args, 1)
    cases["empty"] = (b"", ["--check"], 1)
    cases["unsupported"] = (
        unsupported,
        ["--backend", "llvm", "--object", "-o", "out"],
        1,
    )
    cases["invalid"] = (b"\xff", ["--check"], 1)
    cases["stack"] = (
        cases["check"][0],
        ["--backend", "llvm", "--stack-capacity", "3", "--emit-llvm"],
        0,
    )
    return cases


def schedule(version, repeat=None):
    if repeat is None:
        return lay.schedule(TASKS[version], PAIRS, lay.CACHES, 48, SEEDS[version])
    case, cache = repeat
    return lay.schedule([case], PAIRS, [cache], 96, SEEDS[version] + 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--data", type=Path)
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--repeat", nargs=2, metavar=("CASE", "CACHE"))
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    g.add_argument("--check", action="store_true")
    a = parser.parse_args()
    version = a.version
    if not __debug__ or a.new and (a.data or a.new.exists()):
        parser.error("fresh path, assertions on")
    if a.repeat and (
        a.repeat[0] not in TASKS[version] or a.repeat[1] not in lay.CACHES
    ):
        parser.error("invalid case or cache")
    suffix = "" if not a.repeat else "_" + "_".join(a.repeat)
    root = a.new or a.data or sc.HERE / f"startup{version}{suffix}"
    inputs = cases()
    if a.check or a.new or a.match:
        lib = sc.select(version, a.lib)
        old = s.files(lay.BASE)
        variants = dict(stock=old, split=s.files(NEW))
        assert variants["split"] == lay.variant(old, "split")
        with tempfile.TemporaryDirectory() as work:
            versions = dict(
                base=lay.BASE,
                new=NEW,
                llvm=sc.digest(lib.read_bytes()),
                version=version,
            )
            s.generate(
                Path(work),
                root,
                versions,
                variants,
                inputs,
                schedule(version, a.repeat),
                a.check,
                a.match,
            )
        if a.check:
            return
    env = json.loads((root / "env.json").read_text())
    assert (env["version"], env["new"]) == (version, NEW)
    pilot = json.loads((sc.HERE / "startup_data/env.json").read_text())
    assert all(env["trees"][m] == pilot["trees"][m] for m in ("stock", "split"))
    old = {r["case"]: r for r in sc.read(sc.HERE / "startup_data/outputs.csv")}
    objects = {
        r["module"]: r["obj"]
        for r in sc.read(sc.HERE / f"stages{version}/builds.csv")
        if r["mode"] == "llvm"
    }
    for r in sc.read(root / "outputs.csv"):
        key = r["case"]
        if key in ("object", "dense32"):
            assert r["out"] == objects["compact" if key == "object" else key]
        if key in old and (key != "object" or version == 19):
            assert r == old[key]
    data = s.replay(root, inputs, schedule(version, a.repeat))
    s.report(data)
    for (cache, _, mode, case), g in data.items():
        delta = s.median(100 * (b / a - 1) for a, b, _ in g)
        if delta > 5 or mode == "stock" and delta < -5:
            print("review", case, cache, mode, round(delta, 3))


if __name__ == "__main__":
    main()
