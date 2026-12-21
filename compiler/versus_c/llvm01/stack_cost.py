"""A saved edit to a checked standalone ELF, with and without compiler reuse."""

import argparse
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

import latency
from latency import HERE, ROUNDS, STEPS, TOOLS, read, write
from warm import Process

SEED = 201337
TASKS = ("owner", "stack_loop")
METHODS = (*latency.METHODS, "warm")
PAIRS = (*latency.PAIRS, ("llvm", "llvm"))


def source(task, v):
    text = (HERE / (task + ".nova")).read_text()
    if task == "owner":
        # Distinguish both successful edits from a failing check.
        xs = [2, 5, 8 + v]
        xs[0] += 1
        del xs[1]
        xs.append(sum(xs))
        assert sum(xs) == (22, 24)[v]
        text = (
            text.replace("return 1 }", "return 4 }")
            .replace(
                "if sum(&items) != 22 { return 2 }",
                """let total = sum(&items)
    if total != 22 && total != 24 { return 2 }""",
            )
            .replace("    return 0", "    if total == 24 { return 1 }\n    return 0")
        )
        old, new = "items.push(8)", "items.push(9)"
    else:
        assert task == "stack_loop"
        xs = list(range(4096 + v))
        xs[17] += 7
        del xs[3]
        assert sum(xs) == (8386564, 8390660)[v]
        assert f"s == {sum(xs)} && a.len == {len(xs)} {{ return {v} }}" in text
        old, new = "i < 4096", "i < 4097"
    assert text.count(old) == 1
    return text.replace(old, new) if v else text


def schedule():
    return latency.schedule(TASKS, METHODS, PAIRS, SEED)


def send(p, refs, task, v):
    ref = refs[task, v, "common", p.tool]
    return p.send_text(source(task, v), ref, v, b"")


def prepare(workers, refs):
    diagnostics = {}
    for p in workers.values():
        for task in TASKS:
            for v in (0, 1):
                send(p, refs, task, v)
        for k in (0, 1, 2):
            error = p.reject(k)
            assert diagnostics.setdefault(k, error) == error
            send(p, refs, "owner", k % 2)


def collect(root, check=False):
    if not check:
        assert os.sched_getaffinity(0) == {0}
    with tempfile.TemporaryDirectory() as work, ExitStack() as stack:
        folder = Path(work)
        envs = latency.tools(folder)
        refs = latency.manifest(
            folder, envs, tasks=TASKS, make=source, array_stack=True
        )
        for task in TASKS:
            for v in (0, 1):
                a, b = [refs[task, v, m, "llvm"] for m in latency.METHODS]
                assert a["binary"] == b["binary"]
        workers = {
            t: stack.enter_context(Process(t, envs[t], folder, array_stack=True))
            for t in TOOLS
        }
        prepare(workers, refs)
        print("checked", len(refs), "builds and recovery", flush=True)
        if check:
            if root.exists():
                assert read(root / "builds.csv") == [
                    {k: str(v) for k, v in r.items()} for r in refs.values()
                ]
                print("matched", len(refs))
            return
        root.mkdir()
        data = dict(latency.metadata(), seed=SEED, pilot=["--array-stack"])
        (root / "env.json").write_text(json.dumps(data, indent=2) + "\n")
        write(root / "builds.csv", list(refs.values()))
        memory = [dict(done=0, **p.stats()) for p in workers.values()]
        src = folder / "input.nova"
        pairs = []
        for plan in schedule():
            row = dict(plan)
            task, v, method = plan["task"], plan["edit"], plan["method"]
            for side in "ba" if plan["flip"] else "ab":
                t = plan[side]
                if method == "warm":
                    p = workers[t]
                    times = send(p, refs, task, v)
                    stats = p.stats()
                    times["peak"] = max(stats["peak"], stats["children"])
                else:
                    ref = refs[task, v, method, t]
                    src.write_text(source(task, v))
                    times, binary, obj = latency.measure(
                        folder, envs[t], method, t, src, v, array_stack=True
                    )
                    assert latency.digest(src) == ref["source"]
                    assert (binary, obj) == (ref["binary"], ref["obj"])
                row.update({s + "_" + side: times[s] for s in STEPS})
            pairs.append(row)
            if plan["position"] == len(TASKS) * len(METHODS) * len(PAIRS) - 1:
                done = plan["round"] + 1
                print("round", done, flush=True)
                memory.extend(dict(done=done, **p.stats()) for p in workers.values())
        write(root / "pairs.csv", pairs)
        write(root / "memory.csv", memory)


def report(root):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["cpu"]) == (SEED, ROUNDS, 0)
    builds = read(root / "builds.csv")
    keys = [
        (t, v, m, c)
        for t in TASKS
        for v in (0, 1)
        for m in latency.METHODS
        for c in TOOLS
    ]
    llvm = {}
    for r, key in zip(builds, keys, strict=True):
        t, v, m, c = key
        assert (r["task"], int(r["edit"]), r["method"], r["tool"]) == key
        assert r["source"] == sha256(source(t, v).encode()).hexdigest()
        assert len(r["binary"]) == 64 and len(r["obj"]) == (64 if m == "common" else 0)
        assert 0 < int(r["text"]) < int(r["size"])
        if c == "llvm":
            assert llvm.setdefault((t, v), r["binary"]) == r["binary"]
    memory = defaultdict(list)
    for (n, t), row in zip(
        ((n, t) for n in range(ROUNDS + 1) for t in TOOLS),
        read(root / "memory.csv"),
        strict=True,
    ):
        assert (int(row["done"]), row["tool"]) == (n, t)
        per = sum(pair.count(t) for pair in PAIRS)
        assert int(row["requests"]) == 10 + n * len(TASKS) * per
        memory[t].append(tuple(int(row[k]) for k in ("rss", "peak", "children")))
    for t, rows in memory.items():
        rss, peak, child = zip(*rows)
        assert all(0 < r <= p and c > 0 for r, p, c in rows)
        print("memory", t, rss[0], rss[-1], max(rss) - rss[0], max(peak), max(child))
    groups = defaultdict(list)
    for plan, row in zip(schedule(), read(root / "pairs.csv"), strict=True):
        assert all(row[k] == str(v) for k, v in plan.items())
        for side in ("_a", "_b"):
            times = {s: int(row[s + side]) for s in STEPS}
            assert times["total"] == times["run"] + times["build"]
            assert times["build"] >= sum(times[k] for k in ("front", "object", "link"))
        for s in STEPS:
            a, b = (int(row[s + "_" + side]) for side in "ab")
            if s in ("front", "object", "link") and plan["method"] == "actual":
                assert a == b == 0
                continue
            assert min(a, b) > 0
            groups[plan["task"], plan["method"], plan["a"], plan["b"], s].append(
                (a, b, plan["flip"], plan["edit"])
            )
    latency.summarize(groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--new", type=Path)
    args.add_argument("--check", action="store_true")
    parser.add_argument("--data", type=Path, default=HERE / "stack_cost")
    options = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if options.check:
        collect(options.data, True)
    else:
        if options.new:
            collect(options.new)
        report(options.new or options.data)
