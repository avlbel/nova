"""A9. Process cost only. Isolate with taskset -c 0, keep both owner kits."""
from collections import defaultdict
import csv
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import time

from samples import HERE, LAB, fixtures, expected, check
from measure import FLAGS, digest, run, system, text_size

SEEDS = (31161, 31162)
NAMES = ("wc", "subset-111", "02-1.nova", "last-use", "later-error",
         "08-0", "12-0", "bytes-131032")
TOOLS = ("gcc", "clang")
HEADER = ("cc", "series", "phase", "round", "sample", "order", "a_ns", "b_ns", "a_kib", "b_kib")


def corpus():
    inputs = {"wc": ((LAB / "wc.nova").read_bytes(), ())}
    for key, src, offsets, group in fixtures():
        if key in NAMES and not (group == "A8" and key == "02-1.nova"):
            assert key not in inputs
            inputs[key] = (src, offsets)
    assert set(inputs) == set(NAMES)
    return inputs


def schedule(seed):
    rng = random.Random(seed)
    for phase in ("AA", "AB"):
        orders = {}
        for name in NAMES:
            orders[name] = ["AB", "BA"] * 16
            rng.shuffle(orders[name])
        for i in range(32):
            names = list(NAMES)
            rng.shuffle(names)
            for name in names:
                yield phase, i, name, orders[name][i]


def call(timer, exe, fd, diagnostic):
    if fd is not None:
        os.lseek(fd, 0, 0)
    p = sp.run([timer, exe], stdin=fd, capture_output=True, timeout=30)
    assert p.returncode == (2 if diagnostic else 0) and p.stderr == diagnostic, (
        exe, p.returncode, p.stderr[:200])
    ns, peak = map(int, p.stdout.split())
    assert p.stdout == f"{ns} {peak}\n".encode() and ns > 0 and peak > 0
    return ns, peak


def prepare(root):
    timer = root / "clock"
    run(["gcc", *FLAGS, HERE / "clock.c", "-o", timer])
    rss = []
    for kib in (1024, 16384):
        exe = root / f"touch-{kib}"
        run(["gcc", *FLAGS, "-DBYTES=" + str(kib * 1024), LAB / "clients/touch.c", "-o", exe])
        rss.append(call(timer, exe, None, b"")[1])
    assert 13 * 1024 <= rss[1] - rss[0] <= 17 * 1024
    return timer, rss


def build(root, cc, kit, order):
    root.mkdir()
    dest = {"A": root / "base", "B": root / "both"}
    durations = {}
    for variant in order:
        script = LAB / "build_profile.sh" if variant == "A" else HERE / "build.sh"
        args = ["bash", script, "--cc", cc, kit, dest[variant]]
        start = time.monotonic_ns()
        assert not run(args)
        durations[variant] = time.monotonic_ns() - start
    assert (dest["B"] / "check").read_bytes() == dest["A"].read_bytes()
    tools = {"A": dest["A"], "B": dest["B"] / "suggest"}
    stats = {k: [digest(p.read_bytes()), p.stat().st_size, text_size(p)] for k, p in tools.items()}
    return tools, stats, durations


def series(timer, tools, seed, inputs, encode, manifest):
    fds = {}
    try:
        replies = {}
        for name in NAMES:
            src, offsets = inputs[name]
            old = check(tools["A"], src)
            replies[name] = {"A": old, "B": expected(old, offsets)}
            fd = os.memfd_create(name)
            fds[name] = fd
            assert os.write(fd, src) == len(src)
            description = dict(input=[len(src), digest(src)])
            for key, wire in replies[name].items():
                description[key] = [wire.decode(), len(encode(wire.decode()))]
                for _ in range(2):
                    call(timer, tools[key], fd, wire)
            assert manifest.setdefault(name, description) == description
        for phase, i, name, order in schedule(seed):
            times = {}
            for role in order:
                key = "A" if phase == "AA" else role
                times[role] = call(timer, tools[key], fds[name], replies[name][key])
            yield (phase, i, name, order, times["A"][0], times["B"][0], times["A"][1], times["B"][1])
    finally:
        for fd in fds.values():
            os.close(fd)


def collect(dest, kits):
    import tiktoken
    encode = tiktoken.get_encoding("o200k_base").encode
    env = system()
    env["clang"] = run(["clang", "--version"]).decode().splitlines()[0]
    dest.mkdir()
    inputs = corpus()
    manifest = {}
    with TemporaryDirectory() as work, (dest / "pairs.csv").open("x") as f:
        root = Path(work)
        timer, env["rss_control"] = prepare(root)
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(HEADER)
        for cc, kit in zip(TOOLS, kits, strict=True):
            _, stats, _ = build(root / f"{cc}-warm", cc, kit, "AB")
            env[cc + "_build"] = info = dict(files=stats, elapsed=[])
            for i, seed in enumerate(SEEDS):
                tools, new, durations = build(root / f"{cc}-{i}", cc, kit, ("AB", "BA")[i])
                assert stats == new
                info["elapsed"].append(durations)
                for row in series(timer, tools, seed, inputs, encode, manifest):
                    writer.writerow((cc, i, *row))
                f.flush()
                print(cc, i, durations, flush=True)
    env["samples"] = manifest
    (dest / "meta.json").write_text(json.dumps(env, indent=2, sort_keys=True) + "\n")


def report(dest):
    meta = json.loads((dest / "meta.json").read_text())
    for name, (src, sites) in corpus().items():
        sample = meta["samples"][name]
        assert [len(src), digest(src)] == sample["input"]
        assert expected(sample["A"][0].encode(), sites).decode() == sample["B"][0]
        print(name, "tokens", sample["A"][1], sample["B"][1])
    with (dest / "pairs.csv").open() as f:
        rows = csv.reader(f)
        assert tuple(next(rows)) == HEADER
        groups = defaultdict(list)
        for cc in TOOLS:
            print(cc, meta[cc + "_build"]["files"])
            for i, seed in enumerate(SEEDS):
                cost = meta[cc + "_build"]["elapsed"][i]
                print(cc, i, "build_s", *(f"{cost[k] / 1e9:.3f}" for k in "AB"))
                for phase, rnd, name, order in schedule(seed):
                    row = next(rows)
                    assert row[:6] == [cc, str(i), phase, str(rnd), name, order]
                    a, b, x, y = map(int, row[6:])
                    assert min(a, b, x, y) > 0
                    groups[cc, i, phase, name].append((a, b, x, y, order))
        assert not list(rows)
    noisy = 0
    print("cc series phase input A_us B_us median AB BA max_A_KiB max_B_KiB")
    for key, data in groups.items():
        assert len(data) == 32
        a, b, x, y, _ = zip(*data)
        rel = median(v/u for u, v, *_ in data)
        ratios = [median(v/u for u, v, _, _, o in data if o == order) for order in ("AB", "BA")]
        if key[2] == "AA" and not 0.95 <= rel <= 1.05:
            noisy += 1
        print(*key, f"{median(a)/1000:.1f}", f"{median(b)/1000:.1f}",
              *(f"{value:.4f}" for value in (rel, *ratios)), max(x), max(y))
    print("pairs", sum(map(len, groups.values())), "noisy", noisy, "/", len(groups)//2)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 4):
        raise SystemExit("python3 -B timing.py OUT [OWNER_GCC OWNER_CLANG]")
    folder = Path(sys.argv[1])
    if len(sys.argv) == 4:
        collect(folder, [Path(x).absolute() for x in sys.argv[2:]])
    else:
        report(folder)
