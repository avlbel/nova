"""First and repeated full rebuilds of borrowed readers and a fixed C caller."""

import argparse
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median, quantiles
import subprocess as sp
import tempfile

import latency
from latency import TOOLS, DRIVER, HERE, PYTHON, ROUNDS, digest, read, write
from warm import Process, timing
from build import link
from read_kernels import TASKS, Kernel, source

SEED = 201302
PAIRS = (("gcc", "gcc"), ("llvm", "llvm"), ("gcc", "llvm"), ("clang", "llvm"))
EDITS = {
    "maximum": ("x > total { total = x", "x / 2 > total { total = x / 2", (932, 466)),
    "count": ("% 11", "% 13", (3, 1)),
    "sum": ("% 256", "% 255", (359, 363)),
    "gather": ("xs[x % n]", "xs[(x / 3) % n]", (259, 932)),
}


def version(task, v):
    text = source(task, "llvm")
    a, b, _ = EDITS[task]
    assert text.count(a) == 1
    return text.replace(a, b) if v else text


def answer(task, v):
    return f"{EDITS[task][2][v]}\n".encode()


def schedule():
    rng = Random(SEED)
    keys = [
        (task, phase, a, b)
        for task in TASKS
        for phase in ("first", "warm")
        for a, b in PAIRS
    ]
    flips = {
        (k, v): rng.sample([0, 1] * (ROUNDS // 4), ROUNDS // 2)
        for k in keys
        for v in (0, 1)
    }
    for i in range(ROUNDS):
        for j, k in enumerate(rng.sample(keys, len(keys))):
            task, phase, a, b = k
            yield dict(
                round=i,
                position=j,
                task=task,
                phase=phase,
                a=a,
                b=b,
                edit=i % 2,
                flip=flips[k, i % 2][i // 2],
            )


def archived():
    refs = {}
    for row in read(HERE / "reads/builds.csv"):
        key = row["case"], row["mode"]
        if row["mode"] in TOOLS:
            assert refs.setdefault(key, row["obj"]) == row["obj"]
    return refs


def object_size(obj):
    lines = sp.check_output(["size", "-A", obj], text=True).splitlines()
    return next(int(s.split()[1]) for s in lines if s.split()[:1] == [".text"])


def manifest(parent, host, envs):
    old = archived()
    src = parent / "input.nova"
    obj = parent / "work.o"
    exe = parent / "out"
    refs = {}
    for task in TASKS:
        for v in (0, 1):
            text = version(task, v)
            src.write_text(text)
            for tool in TOOLS:
                if tool == "llvm":
                    sp.run(
                        [
                            PYTHON,
                            "-S",
                            DRIVER,
                            "--library",
                            "--borrow",
                            "--object",
                            src,
                            "-o",
                            obj,
                        ],
                        env=envs[tool],
                        check=True,
                    )
                else:
                    unit = parent / "work.c"
                    unit.write_text(Kernel(text, tool).generate())
                    sp.run(
                        [tool, "-std=c11", "-O2", "-fPIC", "-c", unit, "-o", obj],
                        env=envs[tool],
                        check=True,
                    )
                if v == 0:
                    assert digest(obj) == old[task, tool], (task, tool)
                link(obj, exe, host)
                p = sp.run([exe], capture_output=True, env={"PATH": ""}, timeout=5)
                assert (p.returncode, p.stdout, p.stderr) == (
                    0,
                    answer(task, v),
                    b"",
                ), (task, v, tool, p)
                refs[task, v, tool] = dict(
                    task=task,
                    edit=v,
                    tool=tool,
                    source=digest(src),
                    obj=digest(obj),
                    binary=digest(exe),
                    obj_size=obj.stat().st_size,
                    text=object_size(obj),
                    size=exe.stat().st_size,
                    result=EDITS[task][2][v],
                )
    return refs


def successful(p, task, v, refs):
    return p.send_text(version(task, v), refs[task, v, p.tool], 0, answer(task, v))


def prepare(p, refs):
    for task in TASKS:
        for v in (0, 1):
            successful(p, task, v, refs)
    for k in (0, 1, 2):
        p.reject(k)
        successful(p, "count", k % 2, refs)


def collect(root, check=False):
    if not check:
        assert os.sched_getaffinity(0) == {0}
    with tempfile.TemporaryDirectory() as work, ExitStack() as stack:
        parent = Path(work)
        host = parent / "host.o"
        sp.run(
            ["gcc", "-O2", "-std=c11", "-fPIC", "-c", HERE / "read_host.c", "-o", host],
            check=True,
        )
        envs = latency.tools(parent)
        refs = manifest(parent, host, envs)
        workers = {
            t: stack.enter_context(Process(t, envs[t], parent, host=host))
            for t in TOOLS
        }
        for p in workers.values():
            prepare(p, refs)
        print("checked", len(refs), "builds and recovery", flush=True)
        if check:
            if root.exists():
                assert read(root / "builds.csv") == [
                    {k: str(v) for k, v in r.items()} for r in refs.values()
                ]
                assert (
                    digest(host) == json.loads((root / "env.json").read_text())["host"]
                )
                print("matched", len(refs))
            return
        root.mkdir()
        data = dict(
            latency.metadata(),
            seed=SEED,
            host=digest(host),
            caller=digest(HERE / "read_host.c"),
            abi=digest(HERE / "array_abi.h"),
        )
        (root / "env.json").write_text(json.dumps(data, indent=2) + "\n")
        write(root / "builds.csv", list(refs.values()))
        memory = [dict(done=0, **p.stats()) for p in workers.values()]
        pairs = []
        for plan in schedule():
            row = dict(plan)
            for side in "ba" if plan["flip"] else "ab":
                tool = plan[side]
                with ExitStack() as fresh:
                    p = workers[tool]
                    if plan["phase"] == "first":
                        p = fresh.enter_context(
                            Process(tool, envs[tool], parent, host=host)
                        )
                    times = successful(p, plan["task"], plan["edit"], refs)
                    stats = p.stats()
                row.update({s + "_" + side: val for s, val in times.items()})
                row.update(
                    {s + "_" + side: stats[s] for s in ("rss", "peak", "children")}
                )
            pairs.append(row)
            if plan["position"] == 2 * len(TASKS) * len(PAIRS) - 1:
                done = plan["round"] + 1
                print("round", done, flush=True)
                memory.extend(dict(done=done, **p.stats()) for p in workers.values())
        write(root / "memory.csv", memory)
        write(root / "pairs.csv", pairs)


def report(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["cpu"]) == (SEED, ROUNDS, 0)
    assert env["caller"] == digest(HERE / "read_host.c") and env["abi"] == digest(
        HERE / "array_abi.h"
    )
    builds = read(root / "builds.csv")
    old = archived()
    for row, key in zip(
        builds, ((t, v, c) for t in TASKS for v in (0, 1) for c in TOOLS), strict=True
    ):
        t, v, c = key
        assert (row["task"], int(row["edit"]), row["tool"]) == key
        assert row["source"] == sha256(version(t, v).encode()).hexdigest()
        assert int(row["result"]) == EDITS[t][2][v]
        if v == 0:
            assert row["obj"] == old[t, c]
        assert len(row["obj"]) == len(row["binary"]) == 64
    for tool in TOOLS:
        print(
            "size",
            tool,
            *[
                (min(q), max(q))
                for col in ("obj_size", "text", "size")
                if (q := [int(r[col]) for r in builds if r["tool"] == tool])
            ],
        )
    groups = defaultdict(list)
    memory = defaultdict(list)
    for (n, t), row in zip(
        ((n, t) for n in range(ROUNDS + 1) for t in TOOLS),
        read(root / "memory.csv"),
        strict=True,
    ):
        assert (int(row["done"]), row["tool"]) == (n, t)
        per = {"gcc": 3, "clang": 1, "llvm": 4}[t]
        assert int(row["requests"]) == 14 + n * len(TASKS) * per
        memory[t].append(tuple(int(row[k]) for k in ("rss", "peak", "children")))
    for t, rows in memory.items():
        rss, peak, child = zip(*rows)
        print("memory", t, rss[0], rss[-1], max(rss) - rss[0], max(peak), max(child))
    for plan, row in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        data = []
        for side in ("_a", "_b"):
            times = timing(row, side)
            times.update({k: int(row[k + side]) for k in ("rss", "peak", "children")})
            assert 0 < times["rss"] <= times["peak"] and times["children"] > 0
            data.append(times)
        for k in data[0]:
            groups[row["phase"], row["task"], row["a"], row["b"], k].append(
                (data[0][k], data[1][k], plan["flip"], plan["edit"])
            )
    print(
        "phase task a b stage med_ms_or_KiB(A,B) delta Q1 Q3 first second AB BA edit0 edit1 flag"
    )
    wins = defaultdict(set)
    for key, rows in sorted(groups.items()):
        phase, task, a, b, stage = key
        assert len(rows) == ROUNDS
        rel = [y / x for x, y, *_ in rows]
        q1, q, q3 = quantiles(rel, n=4, method="inclusive")
        parts = [median(rel[: ROUNDS // 2]), median(rel[ROUNDS // 2 :])]
        for j in (2, 3):
            for value in (0, 1):
                subset = [y / x for x, y, f, v in rows if (f, v)[j - 2] == value]
                assert len(subset) == ROUNDS // 2
                parts.append(median(subset))
        mem = stage in ("rss", "peak", "children")
        scale = 1 if mem else 1e6
        flag = (
            abs(q - 1) > 0.05
            if a == b
            else (q > 2 if mem else q <= 0.9 and max(parts) < 1)
        )
        if stage == "total" and a != b and flag:
            wins[phase, task].add(a)
        print(
            *key,
            *(round(median(r[j] for r in rows) / scale, 3) for j in (0, 1)),
            *(round((f - 1) * 100, 2) for f in (q, q1, q3, *parts)),
            int(flag),
        )
    for phase in ("first", "warm"):
        print("passed", phase, sum(len(wins[phase, t]) == 2 for t in TASKS), len(TASKS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--data", type=Path, default=HERE / "read_cost")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.new and (args.new.exists() or args.check):
        parser.error("keep assertions, separate checks and choose fresh output")
    root = args.new or args.data
    if args.check or args.new:
        collect(root, args.check)
    if not args.check:
        report(root)
