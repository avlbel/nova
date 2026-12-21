"""Fresh process latency for two observable edits, including publication."""

import argparse
import json
import os
from pathlib import Path
from random import Random
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile

import level_cost as lc
from level_cost import sc, levels

SEED = 201404
TASKS = ("compact", "mixed32", "dense32")
ROUNDS = 32


def schedule(choice):
    pairs = (("stock", "llvm"), ("llvm", "llvm"), ("llvm", "word"), ("llvm", choice))
    keys = [(name, a, b) for name in TASKS for a, b in pairs]
    rng = Random(SEED)
    values = [(f, v) for f in range(2) for v in range(2)] * (ROUNDS // 4)
    draws = {k: rng.sample(values, len(values)) for k in keys}
    for r in range(ROUNDS):
        for j, k in enumerate(rng.sample(keys, len(keys))):
            name, a, b = k
            flip, variant = draws[k][r]
            yield dict(
                module=name, a=a, b=b, round=r, position=j, flip=flip, variant=variant
            )


def invoke(mode, src, obj, ok):
    cmd = [sys.executable, "-S"]
    if mode == "stock":
        cmd += [sc.HERE.parents[1] / "nova01.py"]
    else:
        cmd += [sc.HERE / "level_worker.py", mode]
    cmd += ["--backend", "llvm", "--object", "--library", src, "-o", obj]
    start = sc.now()
    p = sp.run(cmd, capture_output=True, timeout=60)
    ns = sc.now() - start
    assert not p.stdout and p.returncode == (0 if ok else 1), p.stderr
    if ok:
        assert not p.stderr
    else:
        assert b"true" in p.stderr or b"bool" in p.stderr, p.stderr
    return ns, sc.digest(obj.read_bytes()), p.stderr


def prepare(tmp, choice, p):
    src = tmp / "edit.nova"
    out = tmp / "test.o"
    refs = []
    for name in TASKS:
        errors = set()
        for v in (0, 1):
            text = sc.stage_cases.edit(name, v)
            src.write_text(text)
            for m in ("llvm", "word", choice):
                path = tmp / f"{name}-{v}-{m}.o"
                ir = p.lower(text, m)
                sc.build.write_object(ir, path)
                count = sc.stage_cases.check(tmp, name, path, first_threshold=v)
                obj = sc.digest(path.read_bytes())
                for method in ("stock", m) if m == "llvm" else (m,):
                    assert invoke(method, src, out, True)[1] == obj
                refs.append(
                    dict(
                        module=name,
                        variant=v,
                        mode=m,
                        source=sc.digest(text.encode()),
                        obj=obj,
                        checks=count,
                    )
                )
        src.write_text(sc.stage_cases.edit(name, None))
        for m in ("stock", "llvm", "word", choice):
            old = out.read_bytes()
            _, _, err = invoke(m, src, out, False)
            assert old == out.read_bytes()
            errors.add(err)
        assert len(errors) == 1
    print("checked", len(refs), sum(r["checks"] for r in refs), flush=True)
    return refs


def collect(tmp, root, refs, choice, version, lib):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    env = dict(
        version=version,
        library=sc.digest(lib.read_bytes()),
        choice=choice,
        cpu=0,
        seed=SEED,
        python=sc.platform.python_version(),
        platform=sc.platform.platform(),
    )
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    sc.write(root / "builds.csv", refs)
    ref = {(r["module"], r["variant"], r["mode"]): r["obj"] for r in refs}
    rows = []
    src = tmp / "edit.nova"
    out = tmp / "test.o"
    for plan in schedule(choice):
        if not plan["position"] and plan["round"] % 4 == 0:
            print("round", plan["round"] + 1, flush=True)
        name, v = plan["module"], plan["variant"]
        row = plan.copy()
        for side in "ba" if plan["flip"] else "ab":
            mode = plan[side]
            src.write_text(sc.stage_cases.edit(name, v))
            out.write_bytes(b"old")
            ns, obj, _ = invoke(mode, src, out, True)
            assert obj == ref[name, v, "llvm" if mode == "stock" else mode]
            row[side + "_ns"] = ns
        rows.append(row)
    sc.write(root / "delay.csv", rows)


def replay(root, version, choice):
    env = json.loads((root / "env.json").read_text())
    assert (env["version"], env["choice"], env["cpu"], env["seed"]) == (
        version,
        choice,
        0,
        SEED,
    )
    other = sc.HERE / f"levels{version}"
    assert env["library"] == json.loads((other / "env.json").read_text())["library"]
    old = {(r["module"], r["mode"]): r["obj"] for r in sc.read(other / "builds.csv")}
    refs = sc.read(root / "builds.csv")
    wanted = [
        (name, v, m) for name in TASKS for v in (0, 1) for m in ("llvm", "word", choice)
    ]
    for (name, v, m), r in zip(wanted, refs, strict=True):
        assert (r["module"], int(r["variant"]), r["mode"]) == (name, v, m)
        assert r["source"] == sc.digest(sc.stage_cases.edit(name, v).encode())
        assert (r["obj"] == old[name, m]) == (v == 0)
    data = sc.defaultdict(list)
    for plan, r in zip(schedule(choice), sc.read(root / "delay.csv"), strict=True):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["a_ns"]), int(r["b_ns"])
        assert min(x, y) > 0
        data[r["module"], r["a"], r["b"]].append((x, y, int(r["flip"])))
    print("module A B ms_A ms_B delta% Q1 Q3 AB BA halves")
    for k, g in sorted(data.items()):
        ratios = [100 * (y / x - 1) for x, y, _ in g]
        q1, m, q3 = quantiles(ratios, n=4, method="inclusive")
        split = [
            median(100 * (y / x - 1) for x, y, _ in part) for part in sc.parts(g)[1:]
        ]
        ms = [median(row[i] for row in g) / 1e6 for i in range(2)]
        print(*k, *(round(x, 3) for x in (*ms, m, q1, q3, *split)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--mode", required=True, choices=lc.CANDIDATES)
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--data", type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    a = parser.parse_args()
    if not __debug__ or a.new and (a.data or a.new.exists()):
        parser.error("fresh path, assertions on")
    root = a.new or a.data or sc.HERE / f"{a.mode}_delay{a.version}"
    if a.check or a.new or a.match:
        lib = sc.select(a.version, a.lib)
        with tempfile.TemporaryDirectory() as work, levels.profiles() as p:
            tmp = Path(work)
            refs = prepare(tmp, a.mode, p)
            if a.check:
                return
            if a.new:
                collect(tmp, root, refs, a.mode, a.version, lib)
            if a.match:
                assert sc.read(root / "builds.csv") == [
                    {k: str(v) for k, v in r.items()} for r in refs
                ]
                assert (
                    sc.digest(lib.read_bytes())
                    == json.loads((root / "env.json").read_text())["library"]
                )
    replay(root, a.version, a.mode)


if __name__ == "__main__":
    main()
