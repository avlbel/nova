"""Checked loop forwarding, with two direct native controls on identical inputs."""

import csv
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from ir01 import optimize
from nova01 import Compiler

WORK = (ROOT / "bench01/work.nova").read_text()
MULTI = (HERE / "work.nova").read_text()
TASKS = {
    "scan": (WORK, 1000000, 0),
    "scratch": (WORK, 4096, 0),
    "flights": ((HERE.parent / "flights/staged.nova").read_text(), 500000, 2),
    "summary": (MULTI, 1000000, 1),
    "simple": (
        MULTI.replace("(hash * 31 + keys[j]) % 1000003", "hash + keys[j]"),
        1000000,
        1,
    ),
}
ROUNDS = 25


def answer(name, n):
    if name == "scan":
        return sum((i + 61) % 251 for i in range(n))
    if name == "scratch":
        return sum((i + j + 61) % 251 for i in range(n) for j in range(256))
    state = 61
    high = count = rolling = total = 0
    for _ in range(n):
        state = (state * 1664525 + 1013904223) % 2**32
        if name in ("summary", "simple"):
            key = state % 251
            high = max(key, high)
            count += key >= 100
            rolling = (
                (rolling * 31 + key) % 1000003 if name == "summary" else rolling + key
            )
        else:
            miles = state % 2501
            if miles >= 1000:
                total += (1 + (state >> 16) % 24) * miles
    return total + high + count + rolling


def build(d):
    def cc(*args):
        sp.run([*args], cwd=HERE, check=True)

    flags = ["-O3", "-march=native"]
    cc("cc", *flags, "-c", "driver.c", "-o", d / "driver.o")
    runs = {}
    for task, (src, n, width) in TASKS.items():
        expected = answer(task, n)
        modes = ["ir", "stream", "c", "cpp"]
        if task == "flights":
            modes.append("record")
        for mode in modes:
            exe = d / (task + mode)
            lang = (
                ["g++", "-x", "c++", "-std=c++17"]
                if mode == "cpp"
                else ["cc", "-std=c11"]
            )
            options = []
            if mode not in ("c", "cpp"):
                if mode == "record":
                    c = Compiler(src, opt_ranges=True, fuse_loops=True)
                    header = c.build(library=True)
                    assert c.info["report"]["record_fusion"]
                else:
                    c, _ = optimize(src, stream=mode == "stream")
                    header = c.build(library=True)
                    name = {"flights": "report", "simple": "summary"}.get(task, task)
                    assert c.trace[name]["fused"] == (mode == "stream")
                (d / "generated.h").write_text(header)
                options = ["-DNOVA", "-I", d]
            cc(
                *lang,
                *flags,
                *options,
                "-D" + task.upper(),
                "-c",
                "kernel.c",
                "-o",
                d / "kernel.o",
            )
            cc(lang[0], d / "driver.o", d / "kernel.o", "-o", exe)
            runs[task, mode] = [exe, str(n), str(width), str(expected)]
    return runs


def run():
    with tempfile.TemporaryDirectory() as tmp:
        runs = build(Path(tmp))
        keys = list(runs)
        rng = random.Random(6101)
        rows = []
        for r in range(ROUNDS):
            rng.shuffle(keys)
            for key in keys:
                ns, kib = map(int, sp.check_output(runs[key], text=True).split())
                rows.append([*key, r, ns, kib])
    with (HERE / "results.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["task", "mode", "round", "ns", "peak_kib"])
        writer.writerows(rows)


def report():
    with (HERE / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    for task in TASKS:
        times = {}
        for mode in ["ir", "stream", "record", "c", "cpp"]:
            items = [r for r in rows if r["task"] == task and r["mode"] == mode]
            if not items:
                continue
            ns = times[mode] = [int(r["ns"]) for r in items]
            print(
                task,
                mode,
                statistics.median(ns) / 1e6,
                statistics.median(int(r["peak_kib"]) for r in items),
            )
        print("wins", sum(x < y for x, y in zip(times["stream"], times["ir"])))


if __name__ == "__main__":
    if "--run" in sys.argv:
        run()
    report()
