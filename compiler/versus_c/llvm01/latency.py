"""Balanced cold edit-to-result trials and a common PIC + LLD control."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import shutil
from statistics import median, quantiles
import subprocess as sp
import tempfile
from time import perf_counter_ns

from verify import DRIVER, HERE, NOVA, PROGRAMS, PYTHON, minimal
from build import linker
from versus_c.calls.measure import environment, read, write

SEED, ROUNDS = 201291, 24
TOOLS = ("gcc", "clang", "llvm")
PAIRS = (("gcc", "gcc"), ("gcc", "llvm"), ("clang", "llvm"))
METHODS = ("actual", "common")
TASKS = (*PROGRAMS, "probe")
STEPS = ("total", "build", "run", "peak", "front", "object", "link")
EDIT = {
    "steps": ("25, 16", "25, 14"),
    "invoice": ("due * 7", "due * 9"),
    "threshold": ("div > 9", "div > 12"),
    "probe": ("visit(6, 2)", "visit(6, 3)"),
}


def source(task, v):
    text = (HERE / (task + ".nova")).read_text()
    if task == "probe":
        text += "\nfn main() -> i32 {\n    if visit(6, 2) == 44 { return 0 }\n    return 1\n}\n"
    old, new = EDIT[task]
    assert text.count(old) == 1
    return text.replace(old, new) if v else text


def schedule(tasks=TASKS, methods=METHODS, pairs=PAIRS, seed=SEED):
    rng = Random(seed)
    keys = [(k, m, a, b) for k in tasks for m in methods for a, b in pairs]
    flips = {
        (key, v): rng.sample([0, 1] * (ROUNDS // 4), ROUNDS // 2)
        for key in keys
        for v in range(2)
    }
    for i in range(ROUNDS):
        for j, key in enumerate(rng.sample(keys, len(keys))):
            k, m, a, b = key
            yield dict(
                round=i,
                position=j,
                task=k,
                edit=i % 2,
                method=m,
                a=a,
                b=b,
                flip=flips[key, i % 2][i // 2],
            )


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def tools(folder):
    envs = {}
    for tool in TOOLS:
        env = minimal(os.environ.get("NOVA_LLVM_LIB", "libLLVM.so.19.1"))
        env["PYTHONHASHSEED"] = "0"
        if tool != "llvm":
            path = folder / tool
            path.mkdir()
            # Both actual Nova C invocations request the name 'cc'.
            (path / "cc").symlink_to(shutil.which(tool))
            (path / tool).symlink_to(shutil.which(tool))
            env["PATH"] = os.pathsep.join((str(path), "/usr/bin", "/bin"))
            version = sp.check_output(
                ["cc", "--version"], env=env, text=True
            ).splitlines()[0]
            assert ("clang" in version.lower()) == (tool == "clang"), version
        envs[tool] = env
    return envs


def measure(
    folder, env, method, tool, src, variant, *, array_stack=False, driver=DRIVER
):
    out = folder / "app"
    obj = out.with_suffix(".o")
    for p in (out, obj):
        p.unlink(missing_ok=True)
    if method == "actual":
        cmd = [driver] if tool == "llvm" else [NOVA, "--opt-ir"]
        if tool == "llvm" and array_stack:
            cmd.append("--array-stack")
        cmd += [src, "-o", out]
    else:
        cmd = [HERE / "common.py"]
        if array_stack:
            cmd.append("--array-stack")
        cmd += [tool, src, out]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        start = perf_counter_ns()
        with sp.Popen(
            [PYTHON, "-S", *cmd], env=env, stdout=stdout, stderr=stderr
        ) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        built = perf_counter_ns()
        assert child.returncode == 0, (cmd, stderr.seek(0), stderr.read())
        p = sp.run([out], env={"PATH": ""}, capture_output=True)
        end = perf_counter_ns()
        assert (p.returncode, p.stdout, p.stderr) == (variant, b"", b""), (
            cmd,
            variant,
            p,
        )
        stderr.seek(0)
        assert not stderr.read(), cmd
        stdout.seek(0)
        phases = stdout.read()
    timings = dict(
        total=end - start,
        build=built - start,
        run=end - built,
        peak=usage.ru_maxrss,
        front=0,
        object=0,
        link=0,
    )
    if method == "common":
        timings.update(json.loads(phases))
    else:
        assert not phases
    return timings, digest(out), digest(obj) if obj.exists() else ""


def manifest(folder, envs, *, tasks=TASKS, make=source, array_stack=False):
    refs = {}
    src = folder / "input.nova"
    out = folder / "app"
    for task in tasks:
        for v in range(2):
            src.write_text(make(task, v))
            for method in METHODS:
                for tool in TOOLS:
                    _, binary, obj = measure(
                        folder,
                        envs[tool],
                        method,
                        tool,
                        src,
                        v,
                        array_stack=array_stack,
                    )
                    sections = sp.check_output(
                        ["size", "-A", out], text=True
                    ).splitlines()
                    size = next(
                        int(r.split()[1])
                        for r in sections
                        if r.split()[:1] == [".text"]
                    )
                    refs[task, v, method, tool] = dict(
                        task=task,
                        edit=v,
                        method=method,
                        tool=tool,
                        source=digest(src),
                        binary=binary,
                        obj=obj,
                        size=out.stat().st_size,
                        text=size,
                    )
    return refs


def metadata():
    data = environment(0)
    version = sp.check_output([linker(), "--version"], text=True).strip()
    data["versions"]["lld"] = version
    data.update(seed=SEED, rounds=ROUNDS, flags=["-O2"], common=["-O2", "-fPIC"])
    data["versions"]["llvm"] = Path(
        os.environ.get("NOVA_LLVM_LIB", "libLLVM.so.19.1")
    ).name
    return data


def collect(root):
    assert os.sched_getaffinity(0) == {0}
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        envs = tools(folder)
        refs = manifest(folder, envs)
        root.mkdir()
        (root / "env.json").write_text(json.dumps(metadata(), indent=2) + "\n")
        write(root / "builds.csv", list(refs.values()))
        results = []
        src = folder / "input.nova"
        for plan in schedule():
            if plan["position"] == 0:
                print("round", plan["round"] + 1, flush=True)
            task, v, method = plan["task"], plan["edit"], plan["method"]
            row = dict(plan)
            for side in "ba" if plan["flip"] else "ab":
                tool = plan[side]
                ref = refs[task, v, method, tool]
                src.write_text(source(task, v))
                times, binary, obj = measure(folder, envs[tool], method, tool, src, v)
                assert (binary, obj) == (ref["binary"], ref["obj"]), ref
                row.update({s + "_" + side: times[s] for s in STEPS})
            results.append(row)
        write(root / "pairs.csv", results)


def report(root):
    meta = json.loads((root / "env.json").read_text())
    assert (meta["cpu"], meta["rounds"], meta["seed"]) == (0, ROUNDS, SEED)
    builds = read(root / "builds.csv")
    keys = [
        (k, v, m, t) for k in TASKS for v in range(2) for m in METHODS for t in TOOLS
    ]
    for row, (k, v, m, t) in zip(builds, keys, strict=True):
        assert (row["task"], row["edit"], row["method"], row["tool"]) == (
            k,
            str(v),
            m,
            t,
        )
        assert row["source"] == sha256(source(k, v).encode()).hexdigest()
        assert len(row["binary"]) == 64 and bool(row["obj"]) == (m == "common")
    groups = defaultdict(list)
    for plan, row in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        for s in STEPS:
            a, b = (int(row[s + "_" + side]) for side in "ab")
            if s in ("front", "object", "link") and plan["method"] == "actual":
                assert a == b == 0
                continue
            assert min(a, b) > 0
            groups[plan["task"], plan["method"], plan["a"], plan["b"], s].append(
                (a, b, plan["flip"], plan["edit"])
            )
    summarize(groups)


def summarize(groups, *, limits=None):
    print(
        "task method a b phase med_ms_or_KiB(A,B) delta% Q1 Q3 first second AB BA edit0 edit1 flag"
    )
    for key, rows in sorted(groups.items()):
        assert len(rows) == ROUNDS
        a, b, phase = key[2:]
        ratios = [y / x for x, y, *_ in rows]
        q1, q, q3 = quantiles(ratios, n=4, method="inclusive")
        parts = [median(ratios[: ROUNDS // 2]), median(ratios[ROUNDS // 2 :])]
        for j in (2, 3):
            for value in (0, 1):
                group = [y / x for x, y, f, v in rows if (f, v)[j - 2] == value]
                assert len(group) == ROUNDS // 2
                parts.append(median(group))
        scale = 1 if phase == "peak" else 1e6
        limit = (limits or {}).get((key[1], a, b), 0.9)
        flag = (
            abs(q - 1) > 0.05
            if a == b
            else (q > 2 if phase == "peak" else q <= limit and max(parts) < 1)
        )
        print(
            *key,
            *(round(median(r[j] for r in rows) / scale, 3) for j in (0, 1)),
            *(round((x - 1) * 100, 2) for x in (q, q1, q3, *parts)),
            int(flag),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--match", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    root = args.new or HERE / "latency"
    if args.new:
        collect(root)
    report(root)
    if args.match:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            rows = manifest(folder, tools(folder))
            assert read(root / "builds.csv") == [
                {k: str(v) for k, v in r.items()} for r in rows.values()
            ]
            print("identical", len(rows))
