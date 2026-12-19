"""Clang diagnostic. Only the scalar Nova kernel has vectorization disabled."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.goose.assembly import normalized
from versus_c.wide.measure import (HERE, W, BOUND, SCALAR_FLAGS, Series, base, build, identify,
                                   report, run, sha, verify_backend)

ROOT = HERE/"vector"
SERIES = Series(("ir", "bound", "scalar", "tip"), 191211, 32, BOUND.reps,
                (("ir", "scalar"), ("bound", "scalar"), ("tip", "scalar")))


def same_code(builds, symbols):
    def signatures(rows):
        return {(r["task"], r["mode"], r["symbol"]): r["sha256"]
                for r in rows if r["mode"] in ("ir", "bound", "tip")}
    assert signatures(symbols) == signatures(base.read(HERE/"clang/symbols.csv"))
    for w in W:
        pair = [r for r in builds if int(r["width"]) == w and r["mode"] in ("bound", "scalar")]
        assert len(pair) == 2 and pair[0]["generated"] == pair[1]["generated"]


def verify_results(root):
    env = json.loads((root/"env.json").read_text())
    assert tuple(env["scalar_kernel_only"]) == SCALAR_FLAGS
    assert "clang" in env["versions"]["cc"].lower()
    assert sha(root/"inputs.csv") == sha(HERE/"inputs.csv")
    same_code(base.read(root/"builds.csv"), base.read(root/"symbols.csv"))
    report(root, SERIES)


def check(folder, tools, sanitize, show):
    if sanitize:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    apps, builds, symbols = build(folder, tools, sanitize, SERIES)
    print("validated", len(apps), "kernels")
    if sanitize:
        return
    same_code(builds, symbols)
    for w in W:
        for mode in ("bound", "scalar"):
            ops = normalized(apps[w, mode], "run")
            assert ops and not any("call " in s or "<fn_report" in s for s in ops)
            vector = any(re.search(r"\b[xyz]mm[0-9]+", op) for op in ops)
            assert vector == (mode == "bound")
            print(w, mode, "instructions", len(ops), "vector registers", vector)
            if show:
                print(*ops, sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path)
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--check-build", action="store_true")
    action.add_argument("--show", action="store_true")
    parser.add_argument("--tag", type=Path)
    parser.add_argument("--tip", type=Path)
    opts = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if opts.run or opts.sanitize or opts.check_build or opts.show:
        if not opts.tag or not opts.tip:
            parser.error("supply both --tag and --tip")
        tools = dict(tag=opts.tag.resolve(), tip=opts.tip.resolve())
        verify_backend(True)
        identify(tools)
        with tempfile.TemporaryDirectory() as tmp:
            if opts.run:
                run(opts.run, Path(tmp), tools, SERIES)
                verify_results(opts.run)
            else:
                check(Path(tmp), tools, opts.sanitize, opts.show)
    else:
        verify_results(ROOT)
