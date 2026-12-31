"""A12.2. Adjacent AB and BA with two clocks on the same invocation."""
import csv
import json
import os
from pathlib import Path
import random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from preflight import HERE, LAB, TASKS, hashes, sources
from measure import BASES, FLAGS, KINDS, N, Streams, compile_all, digest, manual, run, save, system

SEEDS = (31221, 31222)
ROUNDS = 16
DIRECT = {True: "self.csv", False: "direct.csv"}
HEADER = ("round", "task", "input", "a", "b", "order", *(
    f"{key}_{i}" for i in range(1, 5) for key in ("wall_ns", "cpu_us", "rss_kib")))


def expected():
    assert digest((LAB / "host.c").read_bytes()) == (
        "fa9580142164755107906f3438ed0b56b4f1f3f6309739888e44c67be5b9e26e")
    assert digest((LAB / "manual.c").read_bytes()) == (
        "7176c64e4d4f2fbd9552d0e64719e76defe1e4b6410947d1fe65cc4bc970edc7")
    result = hashes()
    refs = (LAB / "verified.jsonl").read_text().splitlines()
    result.update({(x["task"], x["variant"]): x["sha256"]
                   for x in map(json.loads, refs) if x["variant"] in BASES})
    for i in (1, 2):
        old = json.loads((HERE / "results" / str(i) / "builds.json").read_text())
        previous = {(x["task"], x["variant"]): x["sha256"] for x in old}
        assert len(result) == 46 and result.items() <= previous.items()
    return result


def schedule(keys, control, seed):
    groups = []
    for task, tag in sorted(keys):
        if not control and not tag.endswith("-bytes"):
            continue
        base = tag if control else tag.removesuffix("-bytes")+"-plain"
        assert (task, base) in keys
        for kind in KINDS:
            groups.append((task, kind, base, tag))
    assert len(set(groups)) == len(groups) == (92 if control else 36)
    assert 2*ROUNDS == N and ROUNDS % 2 == 0
    rng = random.Random(2*seed + int(control))
    directions = {g: ["ABBA", "BAAB"] * (ROUNDS // 2) for g in groups}
    for v in directions.values():
        rng.shuffle(v)
    for i in range(ROUNDS):
        rng.shuffle(groups)
        for group in groups:
            yield i, *group, directions[group][i]


def counters(p):
    assert not p.returncode, (p.returncode, p.stderr[:200])
    ns, cpu, rss = map(int, p.stderr.split())
    assert p.stderr == f"{ns} {cpu} {rss}\n".encode() and min(ns, cpu, rss) > 0
    return ns, cpu, rss


def sensor(root):
    meter = root / "meter"
    run(["gcc", *FLAGS, "-Wall", "-Wextra", "-Werror", HERE / "cpu.c", "-o", meter])
    observations = []
    for kib in (1024, 16384):
        exe = root / ("touch-" + str(kib))
        run(["gcc", *FLAGS, "-DBYTES=" + str(kib * 1024), LAB / "touch.c", "-o", exe])
        p = sp.run([meter, exe], capture_output=True, timeout=10)
        assert not p.stdout
        observations.append(counters(p))
    assert 13*1024 <= observations[1][-1] - observations[0][-1] <= 17*1024
    return meter, observations


class Dual(Streams):
    def invoke(self, exe, task, kind):
        src = self.fds[kind]
        os.lseek(src, 0, 0)
        os.ftruncate(self.out, 0)
        os.lseek(self.out, 0, 0)
        p = sp.run([self.meter, exe], stdin=src, stdout=self.out, stderr=sp.PIPE, timeout=30)
        reading = counters(p)
        want = self.expected[task, kind]
        assert os.pread(self.out, len(want)+1, 0) == want, (exe, task, kind)
        return reading


def record(path, programs, streams, control, seed):
    with path.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(HEADER)
        for row in schedule(programs, control, seed):
            _, task, kind, a, b, order = row
            ids = {"A": a, "B": b}
            values = [streams.invoke(programs[task, ids[side]], task, kind) for side in order]
            writer.writerow((*row, *(v for reading in values for v in reading)))
            f.flush()
    print("complete", seed, path.name, flush=True)


def collect(root, out):
    machine = system()
    meter, checks = sensor(root)
    machine.update(sensor=checks, source=digest((HERE / "cpu.c").read_bytes()),
                   seeds=SEEDS, rounds=ROUNDS)
    ids, files = expected(), sources()
    if out:
        out.mkdir()
        save(out / "machine.json", machine)
    families = {tag: tag.split("-")[-1] for _, tag in ids}

    def compile_one(task, tag, exe):
        if tag in BASES:
            manual(task, tag, exe)
        else:
            name, mode = tag.split("-")
            unit = run([sys.executable, "-BS", HERE / "generate.py", mode, files[task, name]])
            assert not run(["gcc", *FLAGS, "-x", "c", "-", "-o", exe], input=unit)

    prior = None
    streams = Dual(meter, TASKS)
    try:
        for index, seed in enumerate(SEEDS, 1):
            assert system().items() <= machine.items()
            programs, facts = compile_all(root / str(index), ids, compile_one, seed, prior, families)
            assert {(r["task"], r["variant"]): r["sha256"] for r in facts} == ids
            prior = programs
            warm = []
            for (task, tag), exe in programs.items():
                for kind in KINDS:
                    ns, cpu, rss = streams.invoke(exe, task, kind)
                    warm.append(dict(task=task, variant=tag, kind=kind, ns=ns, cpu=cpu, rss=rss))
            if not out:
                print("smoke", index, len(facts), len(warm), flush=True)
                continue
            folder = out / str(index)
            folder.mkdir()
            save(folder / "builds.json", facts)
            save(folder / "warm.json", warm)
            for control, name in DIRECT.items():
                record(folder / name, programs, streams, control, seed)
    finally:
        streams.close()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("taskset -c 0 python3 -BS quartets.py NEW_DIRECTORY|--smoke")
    with TemporaryDirectory() as work:
        collect(Path(work), None if sys.argv[1] == "--smoke" else Path(sys.argv[1]))
