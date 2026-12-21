"""Profile the unmodified LLVM C API path, including a no-timer control."""

import argparse
from collections import defaultdict
from contextlib import contextmanager
import ctypes as C
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
import tempfile
from time import perf_counter_ns as now

import build
import llvm_native
from llvm_backend01 import backend
from versus_c.llvm01 import record_word, stage_cases

HERE = Path(__file__).parent.resolve()
TARGETS = {
    "LLVMParseIRInContext": "parse",
    "LLVMVerifyModule": "verify",
    "LLVMRunPasses": "passes",
    "LLVMTargetMachineEmitToFile": "emit",
}
PARTS = ("front", *TARGETS.values(), "other")
MODES = ("llvm", "word", "combined")
PAIRS = (("llvm", "llvm"), ("llvm", "word"), ("word", "combined"), ("plain", "llvm"))
SEED = 201401
ROUNDS = 64


def digest(b):
    return sha256(b).hexdigest()


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with path.open("x", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


@contextmanager
def observe(stats, enabled):
    # A CLI worker handles exactly one version and one build at a time.
    original = llvm_native.native_api

    def timer(fn, key):
        def call(*args):
            start = now()
            result = fn(*args)
            elapsed = now() - start
            assert key not in stats
            stats[key] = elapsed
            return result

        return call

    def measured(**kwargs):
        lib = original(**kwargs)
        for name, key in TARGETS.items():
            setattr(lib, name, timer(getattr(lib, name), key))
        return lib

    if enabled:
        llvm_native.native_api = measured
    try:
        yield
    finally:
        llvm_native.native_api = original


def lower(text, mode):
    return record_word.lower(text, mode)


def one(path, text, mode, lowerer=lower):
    path.unlink(missing_ok=True)
    stats = {}
    enabled = mode != "plain"
    with observe(stats, enabled):
        begin = now()
        ir = lowerer(text, mode if enabled else "llvm")
        boundary = now()
        build.write_object(ir, path)
        end = now()
    assert set(stats) == (set(TARGETS.values()) if enabled else set())
    stats["front"] = boundary - begin
    stats["other"] = end - begin - sum(stats.values())
    stats["total"] = end - begin
    for part in PARTS:
        stats.setdefault(part, 0)
    return ir, digest(path.read_bytes()), stats


def prepare(tmp, version, sources, modes=MODES, lowerer=lower, *, extra=None):
    archive = {
        r["mode"]: r["obj"]
        for r in read(HERE / "word_speed/builds.csv")
        if r["case"] == "low" and r["tool"] == "gcc"
    }
    rows = []
    for name, text in sources.items():
        ref = backend.lower(text, library=True)[0]
        for mode in modes:
            path = tmp / f"{name}-{mode}.o"
            ir = lowerer(text, mode)
            if mode == "llvm":
                assert ir == ref
            build.write_object(ir, path)
            original = path.read_bytes()
            if name == "compact" and version == 19 and mode in archive:
                assert digest(original) == archive[mode]
            again, code, _ = one(path, text, mode, lowerer)
            assert ir == again and digest(original) == code
            count = stage_cases.check(tmp, name, path)
            size = next(
                int(s.split()[1])
                for s in sp.check_output(["size", "-A", path], text=True).splitlines()
                if s.split()[:1] == [".text"]
            )
            rows.append(
                dict(
                    module=name,
                    mode=mode,
                    source=digest(text.encode()),
                    ir=digest(ir.encode()),
                    obj=code,
                    size=len(original),
                    text=size,
                    checks=count,
                )
            )
            if extra:
                rows[-1].update(extra(path))
    print("verified", version, len(rows), sum(r["checks"] for r in rows), flush=True)
    return rows


def schedule(names, pairs=PAIRS, rounds=ROUNDS, seed=SEED):
    rng = Random(seed)
    keys = [(name, a, b) for name in names for a, b in pairs]
    flips = {key: rng.sample([0, 1] * (rounds // 2), rounds) for key in keys}
    for r in range(rounds):
        for j, key in enumerate(rng.sample(keys, len(keys))):
            name, a, b = key
            yield dict(module=name, a=a, b=b, round=r, position=j, flip=flips[key][r])


def run(tmp, root, version, lib, builds, sources, plans, lowerer=lower):
    assert os.sched_getaffinity(0) == {0}
    env = dict(
        cpu=0,
        machine=next(
            s.split(":", 1)[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        platform=platform.platform(),
        python=platform.python_version(),
        version=version,
        library=digest(lib.read_bytes()),
    )
    root.mkdir()
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    write(root / "builds.csv", builds)
    refs = {(r["module"], r["mode"]): r["obj"] for r in builds}
    rows = []
    for plan in plans:
        if plan["position"] == 0 and plan["round"] % 4 == 0:
            print("round", plan["round"] + 1, flush=True)
        row = plan.copy()
        name = plan["module"]
        for side in "ba" if plan["flip"] else "ab":
            mode = plan[side]
            _, code, stats = one(tmp / "out.o", sources[name], mode, lowerer)
            assert code == refs[name, mode if mode != "plain" else "llvm"]
            for key in (*PARTS, "total"):
                row[side + "_" + key] = stats[key]
        rows.append(row)
    write(root / "times.csv", rows)


def replay(root, version, sources, plans, modes=MODES, lowerer=lower):
    env = json.loads((root / "env.json").read_text())
    assert env["version"] == version and env["cpu"] == 0
    refs = read(root / "builds.csv")
    wanted = [(name, m) for name in sources for m in modes]
    for (name, m), r in zip(wanted, refs, strict=True):
        assert (name, m) == (r["module"], r["mode"])
        text = sources[name]
        assert r["source"] == digest(text.encode()) and r["ir"] == digest(
            lowerer(text, m).encode()
        )
        assert len(r["obj"]) == 64 and int(r["checks"]) > 0
    groups = defaultdict(list)
    for plan, row in zip(plans, read(root / "times.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        data = []
        for side in "ab":
            ns = {k: int(row[side + "_" + k]) for k in (*PARTS, "total")}
            assert sum(ns[p] for p in PARTS) == ns["total"]
            assert min(ns.values()) >= 0 and ns["other"] > 0 and ns["front"] > 0
            assert all((ns[k] == 0) == (row[side] == "plain") for k in TARGETS.values())
            data.append(ns)
        groups[row["module"], row["a"], row["b"]].append((*data, int(row["flip"])))
    return groups


def parts(rows):
    n = len(rows) // 2
    ab = [r for r in rows if not r[2]]
    ba = [r for r in rows if r[2]]
    assert len(ab) == len(ba) == n
    return (rows, ab, ba, rows[:n], rows[n:])


def delta(rows, k):
    return median(b[k] - a[k] for a, b, _ in rows) / 1e6


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print(
        "module A B ms_A ms_B median% Q1 Q3 AB BA halves | paired delta ms total front parse verify passes emit other | passes and emit delta AB BA halves"
    )
    for key, rows in sorted(groups.items()):
        ratios = [100 * (b["total"] / a["total"] - 1) for a, b, _ in rows]
        q1, _, q3 = quantiles(ratios, n=4, method="inclusive")
        _, *split = parts(rows)
        ms = [median(r[i]["total"] for r in rows) / 1e6 for i in (0, 1)]
        diff = [
            median(100 * (b["total"] / a["total"] - 1) for a, b, _ in s) for s in split
        ]
        d = [delta(rows, k) for k in ("total", *PARTS)]
        extra = [delta(s, k) for k in ("passes", "emit") for s in split]
        print(
            *key,
            *(round(x, 3) for x in (*ms, median(ratios), q1, q3, *diff)),
            "|",
            *(round(x, 4) for x in d),
            "|",
            *(round(x, 3) for x in extra) if key[1] != "plain" else ["observer-only"],
        )


def select(version, path=None):
    lib = path or Path(f"/usr/lib/x86_64-linux-gnu/libLLVM-{version}.so")
    os.environ["NOVA_LLVM_LIB"] = str(lib.resolve(strict=True))
    build.target()
    get = llvm_native.load_library().LLVMGetVersion
    get.argtypes = [C.POINTER(C.c_uint)] * 3
    get.restype = None
    parts = [C.c_uint() for _ in range(3)]
    get(*map(C.byref, parts))
    if parts[0].value != version:
        raise ValueError(f"expected LLVM {version}, got {parts[0].value}")
    return lib


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=int, choices=(17, 19), required=True)
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--data", type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--match", action="store_true")
    g.add_argument("--new", type=Path)
    p = parser.parse_args()
    if not __debug__ or p.new and (p.data or p.new.exists()):
        parser.error("keep assertions, use a fresh output directory")
    sources = stage_cases.sources()
    root = p.new or p.data or HERE / f"stages{p.version}"
    if p.check or p.match or p.new:
        lib = select(p.version, p.lib)
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            builds = prepare(tmp, p.version, sources)
            if p.check:
                return
            if p.match:
                assert read(root / "builds.csv") == [
                    {k: str(v) for k, v in r.items()} for r in builds
                ]
                assert json.loads((root / "env.json").read_text())["library"] == digest(
                    lib.read_bytes()
                )
                print("matched", len(builds))
            if p.new:
                run(tmp, root, p.version, lib, builds, sources, schedule(sources))
    report(replay(root, p.version, sources, schedule(sources)))


if __name__ == "__main__":
    main()
