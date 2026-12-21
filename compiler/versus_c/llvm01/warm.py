"""Full rebuilds in separate long-lived compiler processes. No artifact reuse."""

import argparse
from collections import defaultdict
from contextlib import ExitStack
import json
import os
from pathlib import Path
from random import Random
import select
from statistics import median, quantiles
import subprocess as sp
import tempfile
from time import perf_counter_ns

import latency as cold
from latency import TASKS, TOOLS, ROUNDS, HERE, PYTHON, digest, source, read, write

SEED = 201296
PAIRS = (
    (("gcc", "llvm"), ("clang", "llvm"))
    + tuple((t, t) for t in TOOLS)
    + tuple(("cold-" + t, t) for t in TOOLS)
)
BAD = (
    "fn main()->i32{return unknown}",
    "fn main()->i32{return true}",
    None,
    "fn main()->i32{var xs=Array<usize>()\nreturn 0}",
)


def schedule(first=False):
    rng = Random(SEED + int(first))
    keys = (
        [(k, t, t) for k in TASKS for t in TOOLS]
        if first
        else [(k, a, b) for k in TASKS for a, b in PAIRS]
    )
    flips = {
        (key, v): rng.sample([0, 1] * (ROUNDS // 4), ROUNDS // 2)
        for key in keys
        for v in range(2)
    }
    for i in range(ROUNDS):
        for j, key in enumerate(rng.sample(keys, len(keys))):
            k, a, b = key
            yield dict(
                round=i,
                position=j,
                task=k,
                edit=i % 2,
                a=a,
                b=b,
                flip=flips[key, i % 2][i // 2],
            )


def refs():
    return {
        (r["task"], int(r["edit"]), r["tool"]): r
        for r in read(HERE / "latency/builds.csv")
        if r["method"] == "common"
    }


class Process:
    def __init__(self, tool, env, parent, *, host=None, array_stack=False):
        if array_stack and host is not None:
            raise ValueError("standalone program cannot have a host")
        self.array_stack = array_stack
        self.host = host
        self.tool, self.env = tool, env
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.folder = Path(self.temp.name)
        self.src = self.folder / "input.nova"
        self.app = self.folder / "app"
        self.obj = self.folder / "app.o"
        self.p = None
        self.serial = 0
        self.last = 0

    def request(self):
        if self.p is None:
            self.p = sp.Popen(
                [
                    PYTHON,
                    "-S",
                    HERE / "worker.py",
                    self.tool,
                    *(["--array-stack"] if self.array_stack else []),
                    *([self.host] if self.host else []),
                ],
                env=self.env,
                cwd=self.folder,
                stdin=sp.PIPE,
                stdout=sp.PIPE,
            )
        p = self.p
        p.stdin.write(f"{self.serial}\n".encode())
        p.stdin.flush()
        if not select.select([p.stdout], [], [], 30)[0]:
            raise TimeoutError(self.tool)
        result = json.loads(p.stdout.readline())
        assert result["seq"] == self.serial
        self.serial += 1
        self.last = result["children"]
        return result

    def stats(self):
        lines = Path(f"/proc/{self.p.pid}/status").read_text().splitlines()
        values = {
            r.split(":")[0]: int(r.split()[1])
            for r in lines
            if r.startswith(("VmRSS:", "VmHWM:"))
        }
        return dict(
            tool=self.tool,
            requests=self.serial,
            rss=values["VmRSS"],
            peak=values["VmHWM"],
            children=self.last,
        )

    def send(self, task, v, reference):
        return self.send_text(source(task, v), reference, v, b"")

    def send_text(self, text, reference, status, stdout):
        self.src.write_text(text)
        assert digest(self.src) == reference["source"]
        begin = perf_counter_ns()
        response = self.request()
        built = perf_counter_ns()
        assert response["ok"], response
        result = sp.run([self.app], env={"PATH": ""}, capture_output=True, timeout=10)
        end = perf_counter_ns()
        assert (result.returncode, result.stdout, result.stderr) == (
            status,
            stdout,
            b"",
        )
        assert digest(self.src) == reference["source"]
        assert (digest(self.app), digest(self.obj)) == (
            reference["binary"],
            reference["obj"],
        )
        return dict(
            total=end - begin,
            build=built - begin,
            run=end - built,
            **{s: response[s] for s in ("front", "object", "link")},
        )

    def reject(self, k):
        old = (digest(self.app), digest(self.obj))
        text = BAD[k]
        if text is None:
            self.src.unlink()
        else:
            self.src.write_text(text)
        r = self.request()
        assert not r["ok"] and r["error"]
        assert old == (digest(self.app), digest(self.obj))
        assert (not self.src.exists()) if text is None else self.src.read_text() == text
        return r["error"]

    def __enter__(self):
        return self

    def __exit__(self, typ, val, tb):
        try:
            if self.p is not None:
                self.p.stdin.close()
                if typ is not None:
                    self.p.kill()
                try:
                    code = self.p.wait(timeout=10)
                except sp.TimeoutExpired:
                    self.p.kill()
                    self.p.wait()
                    raise
                self.p.stdout.close()
                if typ is None:
                    assert code == 0
        finally:
            self.temp.cleanup()


def prepare(workers, reference):
    diagnostics = {}
    for tool, p in workers.items():
        for k in range(2):
            p.send("invoice", k, reference["invoice", k, tool])
        for k in range(len(BAD) if tool == "llvm" else len(BAD) - 1):
            msg = p.reject(k)
            assert diagnostics.setdefault(k, msg) == msg
            p.send("steps", k % 2, reference["steps", k % 2, tool])
        for task in TASKS:
            for v in range(2):
                p.send(task, v, reference[task, v, tool])
    assert "unknown" in diagnostics[0] and "unsupported" in diagnostics[3]
    print("recovery", diagnostics, flush=True)


def stress(parent, env, reference, root):
    rows = []
    with Process("llvm", env, parent) as p:
        prepare({"llvm": p}, reference)
        rows.append(dict(done=0, **p.stats()))
        for i in range(512):
            task = TASKS[(i // 2) % len(TASKS)]
            p.reject(i % 4)
            p.send(task, i % 2, reference[task, i % 2, "llvm"])
            if i % 16 == 15:
                rows.append(dict(done=i + 1, **p.stats()))
    write(root / "stress.csv", rows)


def collect(root, check):
    reference = refs()
    if not check:
        assert os.sched_getaffinity(0) == {0}
        root.mkdir()
        (root / "env.json").write_text(
            json.dumps(
                dict(
                    cold.metadata(),
                    seed=SEED,
                    manifest=digest(HERE / "latency/builds.csv"),
                ),
                indent=2,
            )
            + "\n"
        )
    with tempfile.TemporaryDirectory() as work:
        parent = Path(work)
        envs = cold.tools(parent)
        with ExitStack() as stack:
            workers = {
                t: stack.enter_context(Process(t, envs[t], parent)) for t in TOOLS
            }
            prepare(workers, reference)
            if check:
                return
            stats = [dict(done=0, **p.stats()) for p in workers.values()]
            pairs = []
            for plan in schedule():
                task, v = plan["task"], plan["edit"]
                row = dict(plan)
                for side in "ba" if plan["flip"] else "ab":
                    raw = plan[side]
                    t = raw.removeprefix("cold-")
                    ref = reference[task, v, t]
                    if raw != t:
                        src = parent / "input.nova"
                        src.write_text(source(task, v))
                        times, binary, obj = cold.measure(
                            parent, envs[t], "common", t, src, v
                        )
                        assert (digest(src), binary, obj) == (
                            ref["source"],
                            ref["binary"],
                            ref["obj"],
                        )
                        times.pop("peak")
                    else:
                        times = workers[t].send(task, v, ref)
                    row.update({s + "_" + side: val for s, val in times.items()})
                pairs.append(row)
                if plan["position"] == len(PAIRS) * len(TASKS) - 1:
                    n = plan["round"] + 1
                    print("round", n, flush=True)
                    stats.extend(dict(done=n, **p.stats()) for p in workers.values())
            write(root / "pairs.csv", pairs)
            write(root / "memory.csv", stats)
        first = []
        for plan in schedule(first=True):
            task, v, t = plan["task"], plan["edit"], plan["a"]
            with Process(t, envs[t], parent) as p:
                times = p.send(task, v, reference[task, v, t])
                first.append(dict(plan, **times, **p.stats()))
        write(root / "first.csv", first)
        stress(parent, envs["llvm"], reference, root)


STAGES = ("total", "build", "run", "front", "object", "link")


def timing(row, side=""):
    result = {k: int(row[k + side]) for k in STAGES}
    assert min(result.values()) > 0
    assert result["total"] == result["build"] + result["run"]
    assert result["build"] >= sum(result[k] for k in ("front", "object", "link"))
    return result


def memory(root, stress=False):
    data = read(root / ("stress.csv" if stress else "memory.csv"))
    tools = ("llvm",) if stress else TOOLS
    steps = range(0, 513, 16) if stress else range(ROUNDS + 1)
    groups = defaultdict(list)
    for (n, t), row in zip(((n, t) for n in steps for t in tools), data, strict=True):
        assert (n, t) == (int(row["done"]), row["tool"])
        offset, per = (18, 20) if t == "llvm" else (16, 16)
        assert int(row["requests"]) == offset + n * (2 if stress else per)
        rss, peak, child = (int(row[k]) for k in ("rss", "peak", "children"))
        assert 0 < rss <= peak and child > 0
        groups[t].append((rss, peak, child))
    for t, rows in groups.items():
        rss, peak, child = zip(*rows)
        change = max(rss) - rss[0]
        print(
            "stress" if stress else "steady",
            t,
            rss[0],
            rss[-1],
            max(rss),
            change,
            max(peak),
            max(child),
            int(change > 8192),
        )


def report(root):
    meta = json.loads((root / "env.json").read_text())
    assert (meta["cpu"], meta["seed"], meta["rounds"]) == (0, SEED, ROUNDS)
    assert meta["manifest"] == digest(HERE / "latency/builds.csv")
    groups = defaultdict(list)
    first = defaultdict(list)
    for flag in (False, True):
        records = read(root / ("first.csv" if flag else "pairs.csv"))
        print("first" if flag else "pairs", len(records))
        for plan, r in zip(schedule(flag), records, strict=True):
            assert all(str(v) == r[k] for k, v in plan.items())
            task, a, b = plan["task"], plan["a"], plan["b"]
            if flag:
                assert a == r["tool"] and int(r["requests"]) == 1
                assert int(r["peak"]) >= int(r["rss"]) > 0 and int(r["children"]) > 0
                first[task, a].append(timing(r)["total"])
            else:
                x, y = timing(r, "_a"), timing(r, "_b")
                for stage in STAGES:
                    groups[task, a, b, stage].append(
                        (x[stage], y[stage], plan["flip"], plan["edit"])
                    )

    for (task, tool), vals in sorted(first.items()):
        assert len(vals) == ROUNDS
        print("start", task, tool, round(median(vals) / 1e6, 3))
    memory(root)
    memory(root, True)
    accepted = defaultdict(set)
    print("task a b phase A_ms B_ms delta Q1 Q3 first second AB BA edit0 edit1 flag")
    for (task, a, b, stage), rows in sorted(groups.items()):
        assert len(rows) == ROUNDS
        rel = [y / x for x, y, *_ in rows]
        q1, q, q3 = quantiles(rel, n=4, method="inclusive")
        parts = [median(rel[: ROUNDS // 2]), median(rel[ROUNDS // 2 :])]
        for j in (2, 3):
            for value in (0, 1):
                subset = [r[1] / r[0] for r in rows if r[j] == value]
                assert len(subset) == ROUNDS // 2
                parts.append(median(subset))
        flag = abs(q - 1) > 0.05 if a == b else q <= 0.9 and max(parts) < 1
        if stage == "total" and b == "llvm" and a in ("gcc", "clang") and flag:
            accepted[task].add(a)
        print(
            task,
            a,
            b,
            stage,
            *(round(median(r[j] for r in rows) / 1e6, 3) for j in (0, 1)),
            *(round((f - 1) * 100, 2) for f in (q, q1, q3, *parts)),
            int(flag),
        )
    print("passed", sum(len(accepted[t]) == 2 for t in TASKS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--new", type=Path)
    mode.add_argument("--data", type=Path)
    args = parser.parse_args()
    if not __debug__ or args.new and args.new.exists():
        parser.error("keep assertions, use a fresh directory")
    if args.check or args.new:
        collect(args.new, args.check)
    if not args.check:
        report(args.new or args.data or HERE / "warm")
