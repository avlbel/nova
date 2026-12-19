"""Cross the compiler and target on the same host, with the original measurements frozen."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.assembly import audit
from versus_c.bits.build import HERE, build, digest, invoke
from versus_c.bits.data import ROUNDS, make_inputs, plan
from versus_c.bits.kernels import OPS, generated, source
from versus_c.bits.measure import collect, edge_checks, metadata, print_summary, validate
from versus_c.calls.measure import read, write

TARGETS = {"base": "x86-64", "v3": "x86-64-v3", "host": "native"}
CC = {"gcc": "cc", "clang": "clang"}
MODES = ("c", "portable", "swar", "auto")
SEED = 191218


def configurations():
    for t, arch in TARGETS.items():
        for label, tool in CC.items():
            for mode in MODES:
                yield f"{label}_{t}_{mode}", tool, ["-O3", "-march="+arch], mode


def pairs():
    for t in TARGETS:
        for label in CC:
            key = f"{label}_{t}_"
            for op, arity in OPS.items():
                yield op, key+"c", key+"c"
                yield op, key+"c", key+"auto"
                if arity == 1:
                    for m in ("c", "auto", "portable"):
                        yield op, key+m, key+"swar"
        for op in ("rotate_left", "rotate_right"):
            yield op, "gcc_"+t+"_auto", "clang_"+t+"_auto"


def bench(root, tmp, sanitize=False):
    if root and root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = metadata(cpu, ROUNDS, SEED, tools=False)
    env["targets"] = TARGETS
    builds = []
    for key, tool, flags, mode in configurations():
        rec = build(tmp/key, mode, sanitize, cc=tool, flags=flags)
        builds.append(dict(rec, mode=key, cc=tool, flags=" ".join(flags)))
    modes = [r["mode"] for r in builds]
    edges = edge_checks(tmp, modes, lambda _: tuple(OPS))
    inputs = make_inputs(tmp)
    for r in inputs:
        for key in modes:
            invoke(tmp/key/"app", list(OPS).index(r["op"]), r["n"], 2,
                   tmp/(r["name"]+"_"+r["op"]))
    print("modes", len(modes), "edges", edges, "full", len(modes)*len(inputs), flush=True)
    if root:
        collect(root, tmp, plan(pairs(), ROUNDS, SEED), ROUNDS, env)
        write(root/"builds.csv", builds)
        write(root/"inputs.csv", inputs)
        write(root/"symbols.csv", audit(tmp, builds))


def report(root):
    env = json.loads((root/"env.json").read_text())
    assert env["targets"] == TARGETS
    builds = read(root/"builds.csv")
    symbols = read(root/"symbols.csv")
    for r, (key, tool, flags, mode) in zip(builds, configurations(), strict=True):
        assert (r["mode"], r["cc"], r["flags"]) == (key, tool, " ".join(flags))
        assert r["driver"] == digest(HERE/"driver.c")
        text = source(mode)
        assert r["source"] == sha256(text.encode()).hexdigest()
        kernel = text if mode == "c" else generated(mode, text)
        assert r["lowered"] == sha256(kernel.encode()).hexdigest()
        assert int(r["ns"]) > 0 and int(r["size"]) > 0
        parts = [s for s in symbols if s["mode"] == key]
        assert {s["symbol"] for s in parts if s["symbol"].startswith("map_")} == {"map_"+k for k in OPS}
        assert all(s["binary"] == r["binary"] for s in parts)
    results = validate(root, plan(pairs(), ROUNDS, SEED), ROUNDS, SEED)
    print_summary(results)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--run", type=Path)
    a.add_argument("--check", action="store_true")
    a.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.check or args.sanitize:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args.run, Path(tmp), args.sanitize)
    if not (args.sanitize or args.check):
        report(args.run or HERE/"fallback")
