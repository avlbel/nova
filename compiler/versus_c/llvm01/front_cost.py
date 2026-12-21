"""Graph analysis and saved edit to executable result for two Nova checkouts."""

import argparse
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

import latency
from latency import HERE, PYTHON, ROUNDS, digest, read, write
import stack_cost

TASKS = ("steps", "probe", "owner", "stack_loop", "batch64", "batch256")
DIRECT = ("old", "llvm")
TOOLS = (*DIRECT, "gcc", "clang")
PAIRS = (("old", "llvm"), ("old", "old"), ("llvm", "llvm"))
MODES = {
    "cli": (201339, (*PAIRS, ("gcc", "llvm"), ("clang", "llvm"))),
    "graph": (201340, PAIRS),
}
COMPILER = HERE.parents[1]


def batch(n, edit):
    def total(seed):
        return sum(((i + seed) * (2 * i + 1) + 17) % (i + 257) for i in range(n))

    assert total(3) != total(4)
    functions = [
        f"fn adjust{i}(x:usize)->usize{{return (x*{2 * i + 1}+17)%{i + 257}}}"
        for i in range(n)
    ]
    pushes = [f"    a.push(adjust{i}({i}+seed))" for i in range(n)]
    return "\n".join(
        functions
        + [
            "fn main()->i32{",
            "    var a=Array<usize>()",
            f"    let seed:usize={3 + edit}",
            *pushes,
            "    var s:usize=0",
            "    var i:usize=0",
            "    while i<a.len {",
            "        s=s+a[i]",
            "        i=i+1",
            "    }",
            f"    if s=={total(3)} {{return 0}}",
            f"    if s=={total(4)} {{return 1}}",
            "    return 2",
            "}",
            "",
        ]
    )


def source(task, v):
    if task in stack_cost.TASKS:
        return stack_cost.source(task, v)
    if task.startswith("batch"):
        return batch(int(task[5:]), v)
    return latency.source(task, v)


def stack(task):
    return task not in ("steps", "probe")


def schedule(mode):
    seed, pairs = MODES[mode]
    return latency.schedule(TASKS, (mode,), pairs, seed)


@contextmanager
def worker(root, t, env):
    p = sp.Popen(
        [PYTHON, "-S", HERE / "front_worker.py", root, t],
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        text=True,
        env=env,
    )

    def ask(text, memory):
        n = ask.seq
        p.stdin.write(json.dumps([n, text, memory]) + "\n")
        p.stdin.flush()
        result = json.loads(p.stdout.readline())
        assert result.pop("seq") == n
        ask.seq += 1
        return result

    ask.seq = 0
    try:
        yield ask
    finally:
        p.stdin.close()
        p.stdout.close()
        if p.wait(timeout=30):
            raise RuntimeError(f"failed {t} graph worker")


def graph(ask, text, *, memory=False):
    r = ask(text, memory)
    ns = r.pop("ns")
    peak = r.pop("peak")
    assert ns > 0 and (peak > 0) == memory
    return ns, peak, r


def command(folder, src, envs, drivers, task, v, t):
    times, exe, obj = latency.measure(
        folder,
        envs[t],
        "actual",
        "llvm" if t in DIRECT else t,
        src,
        v,
        array_stack=stack(task),
        driver=drivers.get(t),
    )
    assert not obj
    return times, exe


def prepare(folder, workers, envs, drivers, inputs):
    src = folder / "input.nova"
    refs = {}
    archive = {
        (r["task"], int(r["edit"]), r["tool"]): r
        for path in ("latency", "stack_cost")
        for r in read(HERE / path / "builds.csv")
        if r["method"] == "actual"
    }
    for (task, v), text in inputs.items():
        src.write_text(text)
        result = dict(task=task, edit=v, source=digest(src), size=src.stat().st_size)
        for t in DIRECT:
            # Warm imports before the allocation measurement.
            _, _, r = graph(workers[t], text)
            _, peak, current = graph(workers[t], text, memory=True)
            assert current == r
            if t == "old":
                result.update(r)
            else:
                assert all(result[k] == x for k, x in r.items())
            result[t + "_bytes"] = peak
            ir = folder / "module.ll"
            flags = ["--array-stack"] if stack(task) else []
            sp.run(
                [PYTHON, "-S", drivers[t], *flags, "--emit-llvm", src, "-o", ir],
                check=True,
                env=envs[t],
            )
            assert result.setdefault("module", digest(ir)) == digest(ir)
        for t in TOOLS:
            _, exe = command(folder, src, envs, drivers, task, v, t)
            result[t] = exe
            if not task.startswith("batch") and t != "old":
                old = archive[task, v, t]
                assert (old["source"], old["binary"]) == (result["source"], exe)
        assert result["old"] == result["llvm"]
        refs[task, v] = result
        print("checked", task, v, flush=True)
    for bad in ("fn main()->i32{return bad}", "fn main()->i32{return true}"):
        src.write_text(bad)
        out = folder / "app"
        before = digest(out)
        errors = []
        for t in DIRECT:
            p = sp.run(
                [PYTHON, "-S", drivers[t], src, "-o", out],
                capture_output=True,
                env=envs[t],
            )
            assert (
                p.returncode == 1
                and p.stderr
                and not p.stdout
                and digest(out) == before
            )
            errors.append(p.stderr)
        assert errors[0] == errors[1]
    return refs


def collect(base, root, check):
    assert base != COMPILER and (base / "ir01.py").is_file()
    if not check:
        assert os.sched_getaffinity(0) == {0}
    with tempfile.TemporaryDirectory() as work, ExitStack() as context:
        folder = Path(work)
        inputs = {(t, v): source(t, v) for t in TASKS for v in (0, 1)}
        envs = latency.tools(folder)
        envs["old"] = envs["llvm"]
        compilers = dict(old=base, llvm=COMPILER)
        drivers = {t: r / "versus_c/llvm01/build.py" for t, r in compilers.items()}
        workers = {
            t: context.enter_context(worker(r, t, envs[t]))
            for t, r in compilers.items()
        }
        refs = prepare(folder, workers, envs, drivers, inputs)
        if check:
            if root.exists():
                for actual, saved in zip(
                    refs.values(), read(root / "builds.csv"), strict=True
                ):
                    assert all(
                        str(v) == saved[k]
                        for k, v in actual.items()
                        if not k.endswith("_bytes")
                    )
                print("matched", len(refs))
            return
        root.mkdir()
        write(root / "builds.csv", list(refs.values()))
        data = latency.metadata()
        data.pop("common")
        data["seed"] = {m: x[0] for m, x in MODES.items()}
        data["compiler"] = {
            t: sp.check_output(["git", "rev-parse", "HEAD"], cwd=r, text=True).strip()
            for t, r in compilers.items()
        }
        (root / "env.json").write_text(json.dumps(data, indent=2) + "\n")
        src = folder / "input.nova"
        for mode in MODES:
            pairs = []
            for plan in schedule(mode):
                if plan["position"] == 0:
                    print(mode, plan["round"] + 1, flush=True)
                row = dict(plan)
                task, v = row["task"], row["edit"]
                text = inputs[task, v]
                ref = refs[task, v]
                for side in "ba" if row["flip"] else "ab":
                    t = row[side]
                    if mode == "cli":
                        src.write_text(text)
                        times, exe = command(folder, src, envs, drivers, task, v, t)
                        assert digest(src) == ref["source"] and exe == ref[t]
                        for s in ("total", "build", "run", "peak"):
                            row[s + "_" + side] = times[s]
                    else:
                        ns, _, r = graph(workers[t], text)
                        assert all(ref[k] == x for k, x in r.items())
                        row["total_" + side] = ns
                pairs.append(row)
            write(root / (mode + ".csv"), pairs)


def report(root):
    data = json.loads((root / "env.json").read_text())
    assert data["cpu"] == 0 and data["rounds"] == ROUNDS
    assert data["seed"] == {m: x[0] for m, x in MODES.items()}
    keys = [(t, v) for t in TASKS for v in (0, 1)]
    for (task, v), row in zip(keys, read(root / "builds.csv"), strict=True):
        assert (row["task"], int(row["edit"])) == (task, v)
        text = source(task, v).encode()
        assert sha256(text).hexdigest() == row["source"] and len(text) == int(
            row["size"]
        )
        assert all(len(row[k]) == 64 for k in (*TOOLS, "ir", "module"))
        assert row["old"] == row["llvm"]
        a, b = [int(row[k + "_bytes"]) for k in DIRECT]
        print(
            "size",
            task,
            v,
            len(text),
            row["functions"],
            row["ops"],
            a,
            b,
            round(100 * (b / a - 1), 2),
        )
    groups = defaultdict(list)
    for mode in MODES:
        for plan, row in zip(schedule(mode), read(root / (mode + ".csv")), strict=True):
            assert all(row[k] == str(v) for k, v in plan.items())
            stages = ("total",)
            if mode == "cli":
                stages += ("build", "run", "peak")
                for side in ("_a", "_b"):
                    assert int(row["total" + side]) == int(row["build" + side]) + int(
                        row["run" + side]
                    )
            for s in stages:
                a, b = (int(row[s + "_" + side]) for side in "ab")
                assert min(a, b) > 0
                groups[plan["task"], mode, plan["a"], plan["b"], s].append(
                    (a, b, plan["flip"], plan["edit"])
                )
    latency.summarize(groups, limits={("cli", "old", "llvm"): 0.95})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--base", type=Path, help="trusted original compiler/ directory"
    )
    parser.add_argument("--data", type=Path, default=HERE / "front_cost")
    exclusive = parser.add_mutually_exclusive_group()
    exclusive.add_argument("--new", type=Path)
    exclusive.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.check or args.new:
        if args.base is None:
            parser.error("pass --base to compare two compiler trees")
        collect(args.base.resolve(), args.new or args.data, args.check)
    if not args.check:
        report(args.new or args.data)
