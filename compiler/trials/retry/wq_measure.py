"""Rebuild all arms for each independent run. Keep failed or noisy runs."""
from argparse import ArgumentParser
import csv
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import platform
from random import Random
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from cards import digest, COMPILER
from wq_corpus import transcript
from forge import BASE, OTHERS, build
from records import save_csv
from wq_seal import verify
from vectors import read

SEEDS = 29102, 29103
PARTS = ("short", "wide")
ROUNDS = 30
COLUMNS = "seed round task block part a b order a_ns b_ns a_wall b_wall a_kib b_kib".split()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def environment():
    tools = {}
    for name in ("gcc", "g++", "ld", "rustc", "python3", "goose", "zig", "blood", "diff", "patch"):
        arg = "version" if name == "zig" else "--version"
        p = sp.run([name, arg], capture_output=True, check=True)
        tools[name] = [(p.stdout+p.stderr).decode().splitlines()[0], digest(Path(shutil.which(name)).read_bytes())]
    cpu = Path("/proc/cpuinfo").read_text().split("\n\n")[0]
    return dict(tools=tools, host=platform.platform(), cpu=cpu.split("model name")[1].splitlines()[0].strip(),
                affinity=sorted(os.sched_getaffinity(0)), quota=Path("/sys/fs/cgroup/cpu.max").read_text().strip(),
                revision=sp.check_output(["git", "rev-parse", "HEAD"], text=True).strip())


def variants(accepted):
    for task in BASE:
        for b in range(6):
            for name in BASE[task] + OTHERS:
                yield (task, b, name), None
            for t, block, sha in sorted(accepted):
                if (t, block) == (task, b):
                    yield (t, b, "n"+sha[:16]), accepted[t, b, sha]


def groups(keys):
    for t, b, name in keys:
        for part in PARTS:
            for a in BASE[t] if name.startswith("n") else BASE[t][:1]:
                yield t, b, part, a, name


def schedule(keys, seed):
    rng = Random(seed)
    arms = list(groups(keys))
    orders = {}
    for key in arms:
        orders[key] = ["AB", "BA"] * (ROUNDS // 2)
        rng.shuffle(orders[key])
    for r in range(ROUNDS):
        rng.shuffle(arms)
        for key in arms:
            yield seed, r, *key, orders[key][r]


def meter(root):
    tool = root / "meter"
    sp.run(["gcc", "-std=c11", "-O2", COMPILER / "bootstrap/driver_meter.c", "-o", tool], check=True)
    return tool


def sample(tool, exe, fixture):
    path, truth = fixture
    log = tool.parent / "usage"
    dest = tool.parent / "result"
    with path.open("rb") as f, dest.open("w+b") as output:
        p = sp.run([tool, log, exe], stdin=f, stdout=output, stderr=sp.PIPE)
        assert not p.returncode and not p.stderr, (exe.name, p.returncode, p.stderr[:300])
        output.seek(0)
        ns = int.from_bytes(output.read(8), "little")
        assert output.read() == truth, (exe.name, path.name)
    wall, rss = map(int, log.read_text().split())
    assert wall >= ns > 0 and rss >= 0
    return ns, wall, rss


def series(seed, accepted, vectors, folder, root):
    tools = meter(root)
    builds, exes, warm = [], {}, []
    items = list(variants(accepted))
    for k, src in items:
        t, b, name = k
        assert k not in exes
        exe = exes[k] = root / f"{t}-{b}-{name}"
        info = build(exe, t, b, name if src is None else "nova", src)
        builds.append(dict(seed=seed, task=t, block=b, name=name, source=digest(src) if src else "", **info))
    save_csv(folder / f"builds-{seed}.csv", builds)
    fixtures = {(t,b,part): read(vectors, t, part, b) for t in BASE for b in range(6) for part in PARTS}
    for (t, b, name), exe in exes.items():
        for part in PARTS:
            ns, wall, rss = sample(tools, exe, fixtures[t,b,part])
            warm.append(dict(seed=seed, task=t, block=b, name=name, part=part, ns=ns, wall=wall, kib=rss))
    save_csv(folder / f"warm-{seed}.csv", warm)
    print(stamp(), seed, "warmed", len(exes), "binaries", flush=True)
    with (folder / f"pairs-{seed}.csv").open("x", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(COLUMNS)
        last = -1
        for line in schedule(exes, seed):
            _, r, t, b, part, a, name, order = line
            if r != last:
                out.flush()
                print(stamp(), seed, "round", r + 1, flush=True)
                last = r
            exe = {"A": exes[t,b,a], "B": exes[t,b,name]}
            pair = {side: sample(tools, exe[side], fixtures[t,b,part]) for side in order}
            w.writerow([*line, *(v for values in zip(pair["A"],pair["B"]) for v in values)])
    print(stamp(), seed, "finished", flush=True)


def main():
    parser = ArgumentParser()
    parser.add_argument("vectors", type=Path)
    parser.add_argument("checks", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if not __debug__ or os.sched_getaffinity(0) != {0}:
        parser.error("keep assertions, use taskset -c 0")
    verify()
    accepted, details = transcript(args.checks)
    args.folder.mkdir()
    save_csv(args.folder / "result.csv", details)
    meta = environment()
    meta["start"] = stamp()
    print(meta["start"], "accepted", len(accepted), flush=True)
    for seed in SEEDS:
        with TemporaryDirectory() as work:
            series(seed, accepted, args.vectors, args.folder, Path(work))
    meta["end"] = stamp()
    (args.folder / "env.json").write_text(json.dumps(meta, indent=1, sort_keys=True)+"\n")


if __name__ == "__main__":
    main()
